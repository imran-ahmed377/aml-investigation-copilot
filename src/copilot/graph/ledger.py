"""The evidence ledger: the core design rule of the project.

Specialists propose findings; the ledger gives each one an ID such as TXN-03.
The writer may cite only those IDs, so the reviewer's citation check is
mechanical and faithfulness can be measured.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from copilot.schemas import CaseReport, FindingDraft, LedgerEntry, SpecialistName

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
    prefix = PREFIX[agent]
    start = sum(1 for entry in existing if entry.agent == agent) + 1
    return [
        LedgerEntry(id=f"{prefix}-{start + i:02d}", agent=agent, round=round_, **d.model_dump())
        for i, d in enumerate(drafts)
    ]


def index(ledger: Iterable[LedgerEntry]) -> dict[str, LedgerEntry]:
    return {entry.id: entry for entry in ledger}


@dataclass(frozen=True)
class CitationCheck:
    unknown_ids: list[str]
    uncited_claims: list[str]

    @property
    def ok(self) -> bool:
        return not self.unknown_ids and not self.uncited_claims


def check_citations(report: CaseReport, ledger: Iterable[LedgerEntry]) -> CitationCheck:
    """Mechanical check: every cited ID exists, and every claim cites a real entry."""
    known = index(ledger)
    unknown: set[str] = set()
    uncited: list[str] = []
    for text, ids in report.cited_items():
        missing = [i for i in ids if i not in known]
        unknown.update(missing)
        if len(missing) == len(ids):
            uncited.append(text)
    return CitationCheck(unknown_ids=sorted(unknown), uncited_claims=uncited)


def render(ledger: Iterable[LedgerEntry]) -> str:
    """Compact text version of the ledger for prompts."""
    lines = []
    for e in ledger:
        refs = ", ".join(f"{r.kind}:{r.ref}" for r in e.evidence)
        lines.append(f"{e.id} [{e.agent}, {e.confidence}] {e.claim} (evidence: {refs})")
    return "\n".join(lines) if lines else "(empty)"
