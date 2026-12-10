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

Node = Callable[[Any], dict[str, Any] | Awaitable[dict[str, Any]]]

_STATUS_AFTER = {"escalate": "escalated", "close": "closed", "more_work": "running"}


@dataclass(frozen=True)
class AgentNodes:
    orchestrator: Node
    transaction_analyst: Node
    money_trail: Node
    screener: Node
    policy: Node
    writer: Node
    reviewer: Node


def route_from_orchestrator(state: InvestigationState, max_steps: int) -> list[Send] | str:
    """Fan out to the delegated specialists, or hand over to the writer."""
    if state.get("done") or not state.get("pending") or state.get("steps", 0) >= max_steps:
        return "writer"
    instructions: dict[str, list[str]] = {}
    for delegation in state["pending"]:
        instructions.setdefault(delegation.agent, []).append(delegation.instruction)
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


def route_from_reviewer(state: InvestigationState, max_review_rounds: int) -> str:
    review = state.get("review")
    if review is None or review.passed or state.get("review_rounds", 0) >= max_review_rounds:
        return "human_review"
    return "orchestrator"


def human_review(state: InvestigationState) -> dict[str, Any]:
    """Pause the run until a person decides. Nothing before interrupt() may have side effects:
    the node re-runs from the top when the run resumes."""
    answer = interrupt(
        {
            "alert_id": state["alert"].alert_id,
            "draft": state["draft"].model_dump(mode="json"),
            "review": state["review"].model_dump(mode="json") if state.get("review") else None,
            "ledger": [entry.model_dump(mode="json") for entry in state.get("ledger", [])],
        }
    )
    decision = Decision.model_validate(answer)
    update: dict[str, Any] = {
        "decision": decision,
        "status": _STATUS_AFTER[decision.action],
        "events": [f"human: {decision.action}" + (f" ({decision.note})" if decision.note else "")],
    }
    if decision.action == "more_work":
        update |= {"gaps": [decision.note or "The investigator asked for more work"], "done": False}
    return update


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
    graph = StateGraph(InvestigationState)
    graph.add_node("orchestrator", nodes.orchestrator)
    for name in SPECIALISTS:
        graph.add_node(name, getattr(nodes, name), input_schema=SpecialistTask)
    graph.add_node("writer", nodes.writer)
    graph.add_node("reviewer", nodes.reviewer)
    graph.add_node("human_review", human_review)

    graph.add_edge(START, "orchestrator")
    graph.add_conditional_edges(
        "orchestrator",
        lambda state: route_from_orchestrator(state, max_steps),
        [*SPECIALISTS, "writer"],
    )
    for name in SPECIALISTS:
        graph.add_edge(name, "orchestrator")
    graph.add_edge("writer", "reviewer")
    graph.add_conditional_edges(
        "reviewer",
        lambda state: route_from_reviewer(state, max_review_rounds),
        ["human_review", "orchestrator"],
    )
    graph.add_conditional_edges("human_review", route_from_human, ["orchestrator", END])

    return graph.compile(
        checkpointer=checkpointer if checkpointer is not None else memory_checkpointer()
    )
