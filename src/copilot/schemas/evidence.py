"""Findings and the evidence ledger entries they become."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from copilot.schemas.common import SpecialistName


class EvidenceRef(BaseModel):
    """A pointer to the data behind a claim."""

    kind: Literal["transaction", "account", "query", "profile", "watchlist", "guidance"]
    ref: str = Field(
        description="Transaction ID, account ID, tool call, watchlist entry ID or guidance URL"
    )
    detail: str | None = Field(default=None, description="Optional short note, e.g. an amount")


class FindingDraft(BaseModel):
    """What a specialist proposes. The ledger assigns the ID."""

    claim: str = Field(min_length=5, max_length=600)
    evidence: list[EvidenceRef] = Field(min_length=1)
    confidence: Literal["low", "medium", "high"] = "medium"


class LedgerEntry(FindingDraft):
    """A finding in the evidence ledger. Reports may only cite these IDs."""

    id: str = Field(pattern=r"^(TXN|TRL|SCR|POL)-\d{2,}$")
    agent: SpecialistName
    round: int = Field(ge=1)
