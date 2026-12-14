"""The case report, the reviewer's verdict and the human decision."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from copilot.schemas.common import Typology

# The three recommendations the writer may make. The human still makes the final decision.
Recommendation = Literal["escalate", "close", "needs_more_work"]


# One sentence in the report. min_length=1 on ledger_ids means every sentence MUST cite at
# least one ledger entry: Pydantic rejects a report with an uncited sentence.
class Claim(BaseModel):
    text: str = Field(min_length=3)
    ledger_ids: list[str] = Field(
        min_length=1, description="IDs of the ledger entries that support this claim"
    )


# One dated event in the case timeline. It must cite the ledger too.
class TimelineEvent(BaseModel):
    when: datetime
    what: str
    ledger_ids: list[str] = Field(min_length=1)


# The full report the writer produces. Summary and rationale must have at least one claim each.
class CaseReport(BaseModel):
    summary: list[Claim] = Field(min_length=1)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    red_flags: list[Claim] = Field(default_factory=list)
    typology: Typology = Typology.NONE
    recommendation: Recommendation
    rationale: list[Claim] = Field(min_length=1)

    # Collect every sentence in the report with its citations, so the reviewer can check all of
    # them in one loop.
    def cited_items(self) -> list[tuple[str, list[str]]]:
        """Every sentence in the report with the ledger IDs it cites."""
        items = [(c.text, c.ledger_ids) for c in [*self.summary, *self.red_flags, *self.rationale]]
        items += [(e.what, e.ledger_ids) for e in self.timeline]
        return items


# The reviewer's result. The lists say exactly what is wrong (unknown IDs, uncited or
# unsupported claims), and `gaps` tells the orchestrator what to fix next.
class ReviewVerdict(BaseModel):
    passed: bool
    unknown_ledger_ids: list[str] = Field(default_factory=list)
    uncited_claims: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list, description="What to investigate or fix next")


# The human investigator's decision, sent when the paused graph is resumed.
# "more_work" sends the case back to the orchestrator with the note as a new gap.
class Decision(BaseModel):
    action: Literal["escalate", "close", "more_work"]
    note: str | None = None
    decided_by: str = "investigator"
