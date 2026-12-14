"""The orchestrator: plans each round and delegates. It never touches data itself."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel

from copilot.agents.base import load_prompt, render_case, run_structured
from copilot.graph.build import Node
from copilot.graph.state import InvestigationState
from copilot.schemas import OrchestratorStep


# A "node factory": it loads the prompt once, then returns the node function that the graph
# calls every round. The inner function remembers `model`, `prompt` and `max_steps` (a closure).
def make_node(model: BaseChatModel, *, max_steps: int) -> Node:
    prompt = load_prompt("orchestrator")

    async def orchestrator(state: InvestigationState) -> dict[str, Any]:
        # Count the rounds, and tell the model how much step budget is left, so it can plan to
        # finish in time.
        round_ = state.get("round", 0) + 1
        message = render_case(state) + f"\n\nStep budget left: {max_steps - state.get('steps', 0)}"
        # No tools: the orchestrator only plans. It never reads data itself.
        step = await run_structured(model, [], prompt, message, OrchestratorStep, "orchestrator")
        targets = ", ".join(d.agent for d in step.delegations) or "writer"
        # The state update. Only the keys listed here change. "steps" and "events" are added to the
        # existing values (they have reducers); the others replace the old values.
        return {
            "round": round_,
            "plan": step.reasoning,
            "pending": step.delegations,
            "done": step.done or not step.delegations,
            "gaps": [],  # the orchestrator has now taken the gaps into account
            "status": "running",
            "steps": 1,
            "events": [f"orchestrator (round {round_}): {step.reasoning} -> {targets}"],
        }

    return orchestrator
