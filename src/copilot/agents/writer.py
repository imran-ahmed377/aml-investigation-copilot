"""The case writer: drafts the report from ledger entries only."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel

from copilot.agents.base import load_prompt, render_case, run_structured
from copilot.graph.build import Node
from copilot.graph.state import InvestigationState
from copilot.schemas import CaseReport


def make_node(model: BaseChatModel) -> Node:
    prompt = load_prompt("writer")

    async def writer(state: InvestigationState) -> dict[str, Any]:
        message = render_case(state)
        if state.get("review") is not None and not state["review"].passed:
            message += f"\n\nThe reviewer's last verdict:\n{state['review'].model_dump_json()}"
        report = await run_structured(model, [], prompt, message, CaseReport, "writer")
        return {
            "draft": report,
            "steps": 1,
            "events": [f"writer: draft recommends {report.recommendation}"],
        }

    return writer
