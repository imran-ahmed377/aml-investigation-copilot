"""The four evidence specialists. Each one is a small tool-using agent with:

- its own prompt (prompts/<name>.md),
- its own read-only MCP tools (see tools/mcp_bridge.py ALLOWLIST),
- a typed output that is turned into ledger entries.

They share one implementation; what differs is captured in SPECS.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from copilot.agents.base import load_prompt, render_task, run_structured
from copilot.graph.build import Node
from copilot.graph.ledger import add_findings
from copilot.graph.state import SpecialistTask
from copilot.schemas import (
    PolicyMatches,
    ScreeningResult,
    SpecialistName,
    TrailAnalysis,
    TransactionAnalysis,
)


# Default for specialists that return nothing besides findings.
def _no_extra(_: Any) -> dict[str, Any]:
    return {}


# Everything that differs between the four specialists: name, output schema, extra updates.
@dataclass(frozen=True)
class SpecialistSpec:
    name: SpecialistName
    schema: type[BaseModel]
    # State updates beyond the ledger entries, e.g. leads or the suspected typology.
    extra_updates: Callable[[Any], dict[str, Any]] = field(default=_no_extra)


# The four specialists. The lambdas copy extra fields from the output into the state:
# the analyst's leads, and the money-trail's suspected typology.
SPECS: dict[SpecialistName, SpecialistSpec] = {
    "transaction_analyst": SpecialistSpec(
        "transaction_analyst", TransactionAnalysis, lambda out: {"leads": out.leads}
    ),
    "money_trail": SpecialistSpec(
        "money_trail", TrailAnalysis, lambda out: {"typology": out.suspected_typology}
    ),
    "screener": SpecialistSpec("screener", ScreeningResult),
    "policy": SpecialistSpec("policy", PolicyMatches),
}


# Build the node for one specialist. Same code for all four; only the spec, prompt and tools
# change.
def make_node(name: SpecialistName, model: BaseChatModel, tools: Sequence[BaseTool]) -> Node:
    spec = SPECS[name]
    prompt = load_prompt(name)

    async def specialist(task: SpecialistTask) -> dict[str, Any]:
        # 1) Run the model with this specialist's tools. 2) Turn its findings into ledger entries
        # with
        # IDs. The model never picks IDs itself: only the ledger does.
        out = await run_structured(model, tools, prompt, render_task(task), spec.schema, name)
        entries = add_findings(task["ledger"], name, out.findings, task["round"])
        return {
            "ledger": entries,
            "steps": 1,
            "events": [f"{name}: {len(entries)} finding(s) {', '.join(e.id for e in entries)}"],
            **spec.extra_updates(out),
        }

    # Give the function the specialist's name, so traces and errors show "money_trail", not
    # "specialist".
    specialist.__name__ = name
    return specialist
