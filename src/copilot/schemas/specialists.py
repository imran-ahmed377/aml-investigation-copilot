"""Typed outputs for the orchestrator and the four evidence specialists."""

from __future__ import annotations

from pydantic import BaseModel, Field

from copilot.schemas.common import SpecialistName, Typology
from copilot.schemas.evidence import FindingDraft


class Lead(BaseModel):
    account_id: str
    why: str


class TransactionAnalysis(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list)
    leads: list[Lead] = Field(default_factory=list, description="Counterparties worth following")


class TrailAnalysis(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list)
    suspected_typology: Typology = Typology.NONE
    accounts_in_pattern: list[str] = Field(default_factory=list)


class NameMatch(BaseModel):
    customer_name: str
    entry_id: str
    listed_name: str
    score: float = Field(ge=0, le=100)


class ScreeningResult(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list)
    name_matches: list[NameMatch] = Field(default_factory=list)


class PolicyMatches(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list)


class Delegation(BaseModel):
    agent: SpecialistName
    instruction: str = Field(min_length=5)


class OrchestratorStep(BaseModel):
    reasoning: str = Field(description="One or two sentences on why this is the next step")
    delegations: list[Delegation] = Field(default_factory=list)
    done: bool = Field(description="True when the ledger holds enough evidence for the writer")
