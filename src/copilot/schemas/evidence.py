"""Findings and the evidence ledger entries they become."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from copilot.schemas.common import SpecialistName


# Evidence must point at real data (a transaction, an account, a watchlist entry...). The
# `kind` field says what sort of thing `ref` points to.
class EvidenceRef(BaseModel):
    """A pointer to the data behind a claim."""

    kind: Literal["transaction", "account", "query", "profile", "watchlist", "guidance"]
    ref: str = Field(
        description="Transaction ID, account ID, tool call, watchlist entry ID or guidance URL"
    )
    detail: str | None = Field(default=None, description="Optional short note, e.g. an amount")


# A finding as a specialist writes it: no ID yet. `evidence` needs at least one reference
# (min_length=1), so a specialist cannot make a claim with nothing behind it.
class FindingDraft(BaseModel):
    """What a specialist proposes. The ledger assigns the ID."""

    claim: str = Field(min_length=5, max_length=600)
    evidence: list[EvidenceRef] = Field(min_length=1)
    confidence: Literal["low", "medium", "high"] = "medium"


# The same finding after the ledger accepts it. It gains an ID such as "TXN-03"; the regex
# pattern below allows only our four prefixes. It also records who found it and in which round.
class LedgerEntry(FindingDraft):
    """A finding in the evidence ledger. Reports may only cite these IDs."""

    id: str = Field(pattern=r"^(TXN|TRL|SCR|POL)-\d{2,}$")
    agent: SpecialistName
    round: int = Field(ge=1)
