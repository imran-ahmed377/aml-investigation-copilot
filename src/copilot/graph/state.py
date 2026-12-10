"""The state that flows through the investigation graph.

Keys annotated with a reducer (`add`) are merged when parallel nodes write to
them in the same step: two specialists can both add ledger entries safely.
Every other key is last-write-wins.
"""

from __future__ import annotations

from operator import add
from typing import Annotated, TypedDict

from copilot.schemas import (
    Alert,
    CaseReport,
    Decision,
    Delegation,
    Lead,
    LedgerEntry,
    ReviewVerdict,
    Typology,
)


class InvestigationState(TypedDict, total=False):
    alert: Alert
    status: str  # running | escalated | closed (awaiting_decision is read from interrupts)

    # Orchestrator
    round: int
    plan: str
    pending: list[Delegation]
    done: bool
    gaps: list[str]  # from the reviewer or the investigator; cleared by the orchestrator

    # Evidence (appended by specialists, possibly in parallel)
    ledger: Annotated[list[LedgerEntry], add]
    leads: Annotated[list[Lead], add]
    typology: Typology

    # Report, review and decision
    draft: CaseReport
    review: ReviewVerdict
    review_rounds: int
    decision: Decision

    # Bookkeeping
    steps: Annotated[int, add]
    events: Annotated[list[str], add]  # human-readable log for the CLI and UI


class SpecialistTask(TypedDict):
    """What the orchestrator sends to one specialist (via langgraph.types.Send)."""

    alert: Alert
    ledger: list[LedgerEntry]
    leads: list[Lead]
    instruction: str
    round: int
