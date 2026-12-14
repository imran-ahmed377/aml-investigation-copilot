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


# The shared "memory" of one investigation. Every node reads it and returns a small dict with
# only the keys it changed; LangGraph merges that dict into the state.
# total=False means every key is optional, because the state fills up as the case goes on.
class InvestigationState(TypedDict, total=False):
    alert: Alert
    status: str  # running | escalated | closed (awaiting_decision is read from interrupts)

    # The orchestrator's plan for the current round. `pending` holds the jobs it handed out.
    # Orchestrator
    round: int
    plan: str
    pending: list[Delegation]
    done: bool
    gaps: list[str]  # from the reviewer or the investigator; cleared by the orchestrator

    # Annotated[..., add]: when two specialists return entries in the same step, LangGraph joins
    # the two lists (old + new) instead of letting the second overwrite the first.
    # Evidence (appended by specialists, possibly in parallel)
    ledger: Annotated[list[LedgerEntry], add]
    leads: Annotated[list[Lead], add]
    typology: Typology

    # Written one at a time by the writer, the reviewer and the human, so no reducer is needed.
    # Report, review and decision
    draft: CaseReport
    review: ReviewVerdict
    review_rounds: int
    decision: Decision

    # `steps` is summed (each node adds 1); the step budget in build.py reads it.
    # Bookkeeping
    steps: Annotated[int, add]
    events: Annotated[list[str], add]  # human-readable log for the CLI and UI


# A specialist does not get the whole state, only this smaller "work order". This keeps
# each specialist focused, and keeps the parallel tasks independent of each other.
class SpecialistTask(TypedDict):
    """What the orchestrator sends to one specialist (via langgraph.types.Send)."""

    alert: Alert
    ledger: list[LedgerEntry]
    leads: list[Lead]
    instruction: str
    round: int
