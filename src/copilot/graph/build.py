"""Wires the agents into a LangGraph state graph.

    START -> orchestrator -> [specialists in parallel] -> orchestrator -> ... -> writer
          -> reviewer -> (gaps: back to orchestrator) -> human_review -> END
                                                       (more work: back to orchestrator)

The agent functions are injected (see AgentNodes), so the same graph runs with
deterministic fakes (tests, dry runs) or with real models.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from copilot.graph.checkpoint import memory_checkpointer
from copilot.graph.state import InvestigationState, SpecialistTask
from copilot.schemas import SPECIALISTS, Decision

# A node is any function (normal or async) that takes the state and returns a dict of updates.
Node = Callable[[Any], dict[str, Any] | Awaitable[dict[str, Any]]]

# The case status after each human decision.
_STATUS_AFTER = {"escalate": "escalated", "close": "closed", "more_work": "running"}


# The seven agent functions, passed in from outside. This is "dependency injection": the
# graph does not care whether an agent is a real model or a fake, so the same graph is used
# for tests, dry runs and real runs. agents/registry.py decides which one each agent gets.
@dataclass(frozen=True)
class AgentNodes:
    orchestrator: Node
    transaction_analyst: Node
    money_trail: Node
    screener: Node
    policy: Node
    writer: Node
    reviewer: Node


# Runs after every orchestrator step and decides where to go next.
def route_from_orchestrator(state: InvestigationState, max_steps: int) -> list[Send] | str:
    """Fan out to the delegated specialists, or hand over to the writer."""
    # Stop gathering evidence and go to the writer when: the orchestrator says it is done, it
    # handed out no jobs, or the step budget is spent (so a confused model cannot loop forever).
    if state.get("done") or not state.get("pending") or state.get("steps", 0) >= max_steps:
        return "writer"
    # Group the jobs by specialist, so each specialist gets ONE task even if the orchestrator gave
    # it two instructions. Two tasks for the same agent would number ledger IDs twice.
    instructions: dict[str, list[str]] = {}
    for delegation in state["pending"]:
        instructions.setdefault(delegation.agent, []).append(delegation.instruction)
    # One Send per specialist. LangGraph runs all of them in parallel, each with its own task.
    return [
        Send(
            agent,
            SpecialistTask(
                alert=state["alert"],
                ledger=list(state.get("ledger", [])),
                leads=list(state.get("leads", [])),
                instruction="\n".join(texts),
                round=state.get("round", 1),
            ),
        )
        for agent, texts in instructions.items()  # one task per agent, so IDs never collide
    ]


# After the review: go to the human if the draft passed, if there is no review, or if we
# are out of review rounds. Otherwise go back to the orchestrator to fix the gaps.
def route_from_reviewer(state: InvestigationState, max_review_rounds: int) -> str:
    review = state.get("review")
    if review is None or review.passed or state.get("review_rounds", 0) >= max_review_rounds:
        return "human_review"
    return "orchestrator"


def human_review(state: InvestigationState) -> dict[str, Any]:
    """Pause the run until a person decides. Nothing before interrupt() may have side effects:
    the node re-runs from the top when the run resumes."""
    # interrupt() pauses the whole graph here. The dict below is what the investigator sees.
    # The run continues only when someone sends Command(resume=<decision>), and then
    # interrupt() returns that decision as `answer`.
    answer = interrupt(
        {
            "alert_id": state["alert"].alert_id,
            "draft": state["draft"].model_dump(mode="json"),
            "review": state["review"].model_dump(mode="json") if state.get("review") else None,
            "ledger": [entry.model_dump(mode="json") for entry in state.get("ledger", [])],
        }
    )
    # Check the answer has the right shape, then record the decision and the new status.
    decision = Decision.model_validate(answer)
    update: dict[str, Any] = {
        "decision": decision,
        "status": _STATUS_AFTER[decision.action],
        "events": [f"human: {decision.action}" + (f" ({decision.note})" if decision.note else "")],
    }
    # "More work": turn the investigator's note into a gap, so the orchestrator plans a new round.
    if decision.action == "more_work":
        update |= {"gaps": [decision.note or "The investigator asked for more work"], "done": False}
    return update


# After the decision: back to the orchestrator for more work, otherwise the case ends.
def route_from_human(state: InvestigationState) -> str:
    return "orchestrator" if state["decision"].action == "more_work" else END


def build_graph(
    nodes: AgentNodes,
    *,
    checkpointer: Any = None,
    max_steps: int = 40,
    max_review_rounds: int = 2,
):
    """Compile the investigation graph. A checkpointer is required for human review."""
    # 1) Add the nodes. Specialists get input_schema=SpecialistTask, so they receive the small
    # work order from Send, not the whole state.
    graph = StateGraph(InvestigationState)
    graph.add_node("orchestrator", nodes.orchestrator)
    for name in SPECIALISTS:
        graph.add_node(name, getattr(nodes, name), input_schema=SpecialistTask)
    graph.add_node("writer", nodes.writer)
    graph.add_node("reviewer", nodes.reviewer)
    graph.add_node("human_review", human_review)

    # 2) Add the edges. Every case starts at the orchestrator.
    graph.add_edge(START, "orchestrator")
    # "Conditional" edges call a routing function to pick the next node. The list at the end
    # names every node the function may return, so LangGraph can draw and check the graph.
    graph.add_conditional_edges(
        "orchestrator",
        lambda state: route_from_orchestrator(state, max_steps),
        [*SPECIALISTS, "writer"],
    )
    # Fan-in: every specialist goes back to the orchestrator. LangGraph waits until all the
    # parallel specialists of a round have finished, then runs the orchestrator once.
    for name in SPECIALISTS:
        graph.add_edge(name, "orchestrator")
    # The writer always hands its draft to the reviewer.
    graph.add_edge("writer", "reviewer")
    # After the review: to the human if the draft passed, back to the orchestrator if not.
    graph.add_conditional_edges(
        "reviewer",
        lambda state: route_from_reviewer(state, max_review_rounds),
        ["human_review", "orchestrator"],
    )
    # After the human: back to the orchestrator for more work, or END.
    graph.add_conditional_edges("human_review", route_from_human, ["orchestrator", END])

    # 3) Compile. The checkpointer saves the state after every step; interrupt() needs it,
    # because a paused run must be stored somewhere until the human answers.
    return graph.compile(
        checkpointer=checkpointer if checkpointer is not None else memory_checkpointer()
    )
