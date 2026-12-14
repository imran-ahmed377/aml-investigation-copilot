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
    # In a cycle every account sends and receives, so pick the account that started it.
    if typology is Typology.CYCLE:
        return edges[0][0]
    # Count how many payments each account sent (out) and received (in).
    # `order` remembers where each account first appears, to break ties.
    out_degree = Counter(source for source, _ in edges)
    in_degree = Counter(target for _, target in edges)
    order = {account: i for i, account in enumerate(a for edge in edges for a in edge)}
    # Pick the score that fits the pattern: receivers for fan-in, senders for fan-out and
    # scatter-gather, and both directions for everything else.
    if typology is Typology.FAN_IN:
        score = in_degree
    elif typology in (Typology.FAN_OUT, Typology.SCATTER_GATHER):
        score = out_degree
    else:
        score = out_degree + in_degree
    # The highest score wins. On a tie, the account that appeared first wins (-order: earlier is
    # bigger), so the result is the same on every run.
    return max(score, key=lambda account: (score[account], -order[account]))


def rule_reason(transactions: int, counterparties: int) -> str:
    """The monitoring rule that 'fired'. Computed the same way for every alert, from what the
    account did, so the reason never leaks the label."""
    # The same simple rules for laundering and normal accounts alike. If the rule looked at the
    # label, the reason would give the answer away to the agents.
    if counterparties >= 10:
        return "many_counterparties"
    if transactions >= 20:
        return "high_velocity"
    return "unusual_activity"
