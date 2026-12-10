"""The case report, the reviewer's verdict and the human decision."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from copilot.schemas.common import Typology

Recommendation = Literal["escalate", "close", "needs_more_work"]


class Claim(BaseModel):
    text: str = Field(min_length=3)
    ledger_ids: list[str] = Field(
        min_length=1, description="IDs of the ledger entries that support this claim"
    )


class TimelineEvent(BaseModel):
    when: datetime
    what: str
    ledger_ids: list[str] = Field(min_length=1)


class CaseReport(BaseModel):
    summary: list[Claim] = Field(min_length=1)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    red_flags: list[Claim] = Field(default_factory=list)
    typology: Typology = Typology.NONE
    recommendation: Recommendation
    rationale: list[Claim] = Field(min_length=1)

    def cited_items(self) -> list[tuple[str, list[str]]]:
        """Every sentence in the report with the ledger IDs it cites."""
        items = [(c.text, c.ledger_ids) for c in [*self.summary, *self.red_flags, *self.rationale]]
        items += [(e.what, e.ledger_ids) for e in self.timeline]
        return items


class ReviewVerdict(BaseModel):
    passed: bool
    unknown_ledger_ids: list[str] = Field(default_factory=list)
    uncited_claims: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list, description="What to investigate or fix next")


class Decision(BaseModel):
    action: Literal["escalate", "close", "more_work"]
    note: str | None = None
    decided_by: str = "investigator"
