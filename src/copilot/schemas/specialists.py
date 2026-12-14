"""Typed outputs for the orchestrator and the four evidence specialists."""

from __future__ import annotations

from pydantic import BaseModel, Field

from copilot.schemas.common import SpecialistName, Typology
from copilot.schemas.evidence import FindingDraft


# A counterparty account the transaction analyst thinks is worth a closer look.
# The money-trail specialist can follow these leads in the next round.
class Lead(BaseModel):
    account_id: str
    why: str


# What each specialist returns. Every output has a `findings` list (these go into the ledger);
# some add extra structured data, like leads or name matches.
# Output of the transaction analyst: findings, plus leads to follow.
class TransactionAnalysis(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list)
    leads: list[Lead] = Field(default_factory=list, description="Counterparties worth following")


# Output of the money-trail specialist: findings, plus the pattern it suspects and the
# accounts that form that pattern.
class TrailAnalysis(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list)
    suspected_typology: Typology = Typology.NONE
    accounts_in_pattern: list[str] = Field(default_factory=list)


# One fuzzy name match between a customer and a watchlist entry. The score is 0 to 100.
class NameMatch(BaseModel):
    customer_name: str
    entry_id: str
    listed_name: str
    score: float = Field(ge=0, le=100)


# Output of the screener: findings, plus the raw name matches.
class ScreeningResult(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list)
    name_matches: list[NameMatch] = Field(default_factory=list)


# Output of the policy specialist: findings that link the case to official guidance.
class PolicyMatches(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list)


# One job the orchestrator hands to one specialist, written as a plain instruction.
class Delegation(BaseModel):
    agent: SpecialistName
    instruction: str = Field(min_length=5)


# What the orchestrator returns each round: why, which jobs to hand out, and whether the
# evidence is now enough to write the report.
class OrchestratorStep(BaseModel):
    reasoning: str = Field(description="One or two sentences on why this is the next step")
    delegations: list[Delegation] = Field(default_factory=list)
    done: bool = Field(description="True when the ledger holds enough evidence for the writer")
