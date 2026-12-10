"""Pure helpers for building the alert queue (scripts/build_alerts.py)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from copilot.schemas import Typology


def central_account(edges: Sequence[tuple[str, str]], typology: Typology) -> str:
    """The account an alert would most plausibly fire on, for one laundering attempt.

    edges are (from_account, to_account) in time order. Fan-in style patterns centre on
    the receiver, fan-out style on the sender, cycles on the first sender.
    """
    if not edges:
        raise ValueError("An attempt needs at least one edge")
    if typology is Typology.CYCLE:
        return edges[0][0]
    out_degree = Counter(source for source, _ in edges)
    in_degree = Counter(target for _, target in edges)
    order = {account: i for i, account in enumerate(a for edge in edges for a in edge)}
    if typology is Typology.FAN_IN:
        score = in_degree
    elif typology in (Typology.FAN_OUT, Typology.SCATTER_GATHER):
        score = out_degree
    else:
        score = out_degree + in_degree
    return max(score, key=lambda account: (score[account], -order[account]))


def rule_reason(transactions: int, counterparties: int) -> str:
    """The monitoring rule that 'fired'. Computed the same way for every alert, from what the
    account did, so the reason never leaks the label."""
    if counterparties >= 10:
        return "many_counterparties"
    if transactions >= 20:
        return "high_velocity"
    return "unusual_activity"
