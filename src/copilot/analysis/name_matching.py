"""Fuzzy name screening against a watchlist, with scores you can explain."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process, utils

from copilot.schemas import NameMatch


@dataclass(frozen=True)
class WatchEntry:
    entry_id: str
    name: str
    aliases: Sequence[str] = field(default_factory=tuple)


def screen(
    name: str, entries: Sequence[WatchEntry], threshold: float = 85.0, limit: int = 5
) -> list[NameMatch]:
    """Best-scoring entries for `name`, matching on names and aliases. Word order is ignored."""
    choices: list[str] = []
    owners: list[WatchEntry] = []
    for entry in entries:
        for candidate in (entry.name, *entry.aliases):
            choices.append(candidate)
            owners.append(entry)
    hits = process.extract(
        name,
        choices,
        scorer=fuzz.token_sort_ratio,
        processor=utils.default_process,
        score_cutoff=threshold,
        limit=None,
    )
    best: dict[str, NameMatch] = {}
    for listed_name, score, i in hits:
        owner = owners[i]
        if owner.entry_id not in best or score > best[owner.entry_id].score:
            best[owner.entry_id] = NameMatch(
                customer_name=name,
                entry_id=owner.entry_id,
                listed_name=listed_name,
                score=round(float(score), 1),
            )
    return sorted(best.values(), key=lambda m: m.score, reverse=True)[:limit]
