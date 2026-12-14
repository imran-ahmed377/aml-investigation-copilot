"""Pydantic models for everything agents read or write. No agent returns free text."""

# Re-export every schema, so the rest of the code can write `from copilot.schemas import Alert`.
# The files below are grouped by topic: the alert, shared names, evidence, specialist outputs
# and the final report.
from copilot.schemas.alert import Alert
from copilot.schemas.common import SPECIALISTS, SpecialistName, Typology
from copilot.schemas.evidence import EvidenceRef, FindingDraft, LedgerEntry
from copilot.schemas.report import (
    CaseReport,
    Claim,
    Decision,
    Recommendation,
    ReviewVerdict,
    TimelineEvent,
)
from copilot.schemas.specialists import (
    Delegation,
    Lead,
    NameMatch,
    OrchestratorStep,
    PolicyMatches,
    ScreeningResult,
    TrailAnalysis,
    TransactionAnalysis,
)

__all__ = [
    "SPECIALISTS",
    "Alert",
    "CaseReport",
    "Claim",
    "Decision",
    "Delegation",
    "EvidenceRef",
    "FindingDraft",
    "Lead",
    "LedgerEntry",
    "NameMatch",
    "OrchestratorStep",
    "PolicyMatches",
    "Recommendation",
    "ReviewVerdict",
    "ScreeningResult",
    "SpecialistName",
    "TimelineEvent",
    "TrailAnalysis",
    "TransactionAnalysis",
    "Typology",
]
