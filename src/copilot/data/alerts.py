"""Pure helpers for building the alert queue (scripts/build_alerts.py)."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta

from copilot.schemas import Typology

DAY = timedelta(days=1)

# An alert window: (start, end), both at midnight. The end is the first moment NOT in the window.
Window = tuple[datetime, datetime]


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


# Midnight at the start of the day `ts` falls on.
def day_start(ts: datetime) -> datetime:
    return ts.replace(hour=0, minute=0, second=0, microsecond=0)


def attempt_window(times: Sequence[datetime], data_start: datetime, data_end: datetime) -> Window:
    """Whole days from the day before an attempt's first transaction to the end of the day after
    its last one, kept inside the loaded data (data_start and data_end are midnights).

    Whole days matter: a window starting at 14:27 instead of midnight would show that an attempt
    began then, which no clean alert would do (docs/adr/0006-no-leaks-through-dates.md).
    """
    start = day_start(min(times)) - DAY
    end = day_start(max(times)) + 2 * DAY
    return max(start, data_start), min(end, data_end)


def pick_clean_partner(
    window: Window,
    active_by_day: Mapping[datetime, Sequence[str]],
    used: set[str],
    rng: random.Random,
    fits: Callable[[str], bool] = lambda account: True,
) -> str | None:
    """A clean account to take a COPY of a laundering alert's window: one that was active (paid 2 or
    more accounts) on a day inside the window, has no alert yet and passes `fits`. None if there
    is none.

    Copying windows means clean and laundering alerts have the same lengths, start times and
    dates, so none of those can hint at the answer. build_alerts.py uses `fits` to also demand
    the same alert reason as the laundering alert.
    """
    # Every day the window covers, then every unused active account on those days.
    day, candidates = window[0], []
    while day < window[1]:
        candidates += [account for account in active_by_day.get(day, ()) if account not in used]
        day += DAY
    # dict.fromkeys drops repeats (an account active on two days) but keeps the order, so the same
    # seed always gives the same shuffle.
    candidates = list(dict.fromkeys(candidates))
    rng.shuffle(candidates)
    # Try them in that random order and take the first that fits. `fits` can be slow (a database
    # query), so stopping early matters: most windows have thousands of candidates.
    return next((account for account in candidates if fits(account)), None)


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
