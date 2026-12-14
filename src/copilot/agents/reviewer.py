"""The reviewer: a mechanical citation check, then a model check of support.

Cheap check first: if any cited ID is missing from the ledger, the draft goes
back without spending a model call.
"""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, Field

from copilot.agents.base import load_prompt, render_case, run_structured
from copilot.graph.build import Node
from copilot.graph.ledger import check_citations
from copilot.graph.state import InvestigationState
from copilot.schemas import ReviewVerdict


# What the review model returns. It is smaller than ReviewVerdict on purpose: the model only
# judges support; the citation check is done by code, not by the model.
class SupportJudgement(BaseModel):
    unsupported_claims: list[str] = Field(
        default_factory=list,
        description="Claims, verbatim, that their cited entries do not support",
    )
    gaps: list[str] = Field(default_factory=list, description="What the orchestrator should fix")


def make_node(model: BaseChatModel) -> Node:
    prompt = load_prompt("reviewer")

    async def reviewer(state: InvestigationState) -> dict[str, Any]:
        rounds = state.get("review_rounds", 0) + 1
        # Step 1, free and certain: plain code checks that every cited ID exists in the ledger.
        check = check_citations(state["draft"], state.get("ledger", []))
        if not check.ok:
            # If that fails, send the draft back at once, with no model call.
            verdict = ReviewVerdict(
                passed=False,
                unknown_ledger_ids=check.unknown_ids,
                uncited_claims=check.uncited_claims,
                gaps=[f"Cite only ledger IDs. Unknown: {', '.join(check.unknown_ids) or 'none'}"],
            )
        else:
            # Step 2, only when the citations are valid: a model checks whether each cited entry
            # really
            # supports its sentence. That needs understanding, so it needs a model.
            judgement = await run_structured(
                model, [], prompt, render_case(state), SupportJudgement, "reviewer"
            )
            verdict = ReviewVerdict(
                passed=not judgement.unsupported_claims,
                unsupported_claims=judgement.unsupported_claims,
                gaps=judgement.gaps if judgement.unsupported_claims else [],
            )
        # The verdict's gaps go into the state, so the orchestrator sees them on the next round.
        outcome = "passed" if verdict.passed else "sent back"
        return {
            "review": verdict,
            "review_rounds": rounds,
            "gaps": verdict.gaps,
            "steps": 1,
            "events": [f"reviewer (round {rounds}): {outcome}"],
        }

    return reviewer
