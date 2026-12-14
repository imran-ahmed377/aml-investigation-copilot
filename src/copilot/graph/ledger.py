"""The evidence ledger: the core design rule of the project.

Specialists propose findings; the ledger gives each one an ID such as TXN-03.
The writer may cite only those IDs, so the reviewer's citation check is
mechanical and faithfulness can be measured.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from copilot.schemas import CaseReport, FindingDraft, LedgerEntry, SpecialistName

# Each specialist has its own ID prefix, so an ID tells you at a glance who found it.
PREFIX: dict[SpecialistName, str] = {
    "transaction_analyst": "TXN",
    "money_trail": "TRL",
    "screener": "SCR",
    "policy": "POL",
}


def add_findings(
    existing: Sequence[LedgerEntry],
    agent: SpecialistName,
    drafts: Iterable[FindingDraft],
    round_: int,
) -> list[LedgerEntry]:
    """Return NEW entries for `drafts`, numbered after the agent's existing entries.

    Each agent numbers only its own prefix, so specialists running in parallel
    never collide. The graph state appends the result with an `add` reducer.
    """
    # Count this agent's existing entries, then number the new ones after them:
    # if the ledger already has TXN-01 and TXN-02, the next finding becomes TXN-03.
    prefix = PREFIX[agent]
    start = sum(1 for entry in existing if entry.agent == agent) + 1
    # Copy each draft's fields into a full LedgerEntry. `:02d` pads the number: 3 becomes "03".
    return [
        LedgerEntry(id=f"{prefix}-{start + i:02d}", agent=agent, round=round_, **d.model_dump())
        for i, d in enumerate(drafts)
    ]


# Look up entries by ID: {"TXN-01": entry, ...}.
def index(ledger: Iterable[LedgerEntry]) -> dict[str, LedgerEntry]:
    return {entry.id: entry for entry in ledger}


# The result of check_citations. `ok` is True only when nothing is wrong.
@dataclass(frozen=True)
class CitationCheck:
    unknown_ids: list[str]
    uncited_claims: list[str]

    @property
    def ok(self) -> bool:
        return not self.unknown_ids and not self.uncited_claims


def check_citations(report: CaseReport, ledger: Iterable[LedgerEntry]) -> CitationCheck:
    """Mechanical check: every cited ID exists, and every claim cites a real entry."""
    # Go through every sentence of the report.
    # An ID that is not in the ledger is "unknown" (the writer made it up or mistyped it).
    # A sentence whose IDs are ALL unknown has no real support, so it counts as "uncited".
    known = index(ledger)
    unknown: set[str] = set()
    uncited: list[str] = []
    for text, ids in report.cited_items():
        missing = [i for i in ids if i not in known]
        unknown.update(missing)
        if len(missing) == len(ids):
            uncited.append(text)
    return CitationCheck(unknown_ids=sorted(unknown), uncited_claims=uncited)


# Turn the ledger into short text lines, one per entry, so it can be pasted into a prompt.
# Example: "TXN-01 [transaction_analyst, high] 48 transfers in 3 days (evidence: ...)".
def render(ledger: Iterable[LedgerEntry]) -> str:
    """Compact text version of the ledger for prompts."""
    lines = []
    for e in ledger:
        refs = ", ".join(f"{r.kind}:{r.ref}" for r in e.evidence)
        lines.append(f"{e.id} [{e.agent}, {e.confidence}] {e.claim} (evidence: {refs})")
    return "\n".join(lines) if lines else "(empty)"
