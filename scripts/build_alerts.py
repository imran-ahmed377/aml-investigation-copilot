"""Build the alert queue from the loaded data.

    python scripts/build_alerts.py --dev 60 --final 150 [--seed 11]

Positives: one alert per complete laundering attempt, on the attempt's central account, with a
window of whole days around the attempt.
Hard negatives: active accounts that never touch a laundering transaction. Each one copies the
window of one positive and gets the same reason from the monitoring rule, so window lengths,
times, dates and reasons cannot hint at the answer (docs/adr/0006-no-leaks-through-dates.md).
Every alert's `reason` comes from the same rule (copilot.data.alerts.rule_reason), never from
the label.

Writes investigation.alerts (what agents see) and eval.alert_truth (what scoring sees),
and exports evals/cases/{dev,final}.jsonl. Run as the owner role (DATABASE_URL).
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

import psycopg

from copilot.config import get_settings
from copilot.data.alerts import (
    DAY,
    Window,
    attempt_window,
    central_account,
    day_start,
    pick_clean_partner,
    rule_reason,
)
from copilot.schemas import Typology

# Every transaction of every COMPLETE laundering attempt, in time order. An attempt is complete
# when all the rows the pattern file lists for it (n_rows) were loaded. Attempts cut short by the
# loader's date cutoff are left out: half a pattern would make the typology unfair to judge.
# This reads the eval schema, which is fine here: this script builds the test set, it is not an
# agent.
ATTEMPTS_SQL = """
WITH complete AS (
    SELECT a.attempt_id
    FROM eval.laundering_attempts a
    JOIN eval.attempt_transactions atx USING (attempt_id)
    GROUP BY a.attempt_id, a.n_rows
    HAVING count(*) = a.n_rows
)
SELECT a.attempt_id, a.typology, t.from_account, t.to_account, t.ts
FROM complete
JOIN eval.laundering_attempts a USING (attempt_id)
JOIN eval.attempt_transactions atx USING (attempt_id)
JOIN investigation.transactions t USING (txn_id)
ORDER BY a.attempt_id, t.ts
"""

# "Dirty" accounts: every account that sent or received at least one laundering transaction.
DIRTY_SQL = """
CREATE TEMP TABLE dirty ON COMMIT DROP AS
SELECT t.from_account AS account_id
FROM investigation.transactions t JOIN eval.transaction_labels l USING (txn_id)
WHERE l.is_laundering
UNION
SELECT t.to_account
FROM investigation.transactions t JOIN eval.transaction_labels l USING (txn_id)
WHERE l.is_laundering
"""

# Candidates for "hard negatives": every clean account that paid 2 or more different accounts
# on a day, with that day (about 480,000 account-days). Why 2: the laundering accounts that need
# a partner deal with as few as 2 accounts in their window. A floor of 5 made quiet partners
# impossible, and was itself a hint. What makes a negative hard is step 3: the same reason in the
# same window. Sorted, so the same seed always gives the same alerts.
ACTIVE_CLEAN_SQL = """
SELECT date_trunc('day', ts) AS day, from_account AS account_id
FROM investigation.transactions
WHERE from_account NOT IN (SELECT account_id FROM dirty)
GROUP BY 1, 2
HAVING count(DISTINCT to_account) >= 2
ORDER BY 1, 2
"""

# The first and last moments in the loaded data. Windows are kept inside these.
DATA_RANGE_SQL = "SELECT min(ts), max(ts) FROM investigation.transactions"

# How many transactions and counterparties an account had in the alert window. rule_reason()
# turns these two numbers into the alert's reason. BETWEEN, like the MCP transaction tools, so
# the reason counts the same rows the agents will see.
STATS_SQL = """
SELECT count(*) AS transactions,
       count(DISTINCT CASE WHEN from_account = %(a)s THEN to_account ELSE from_account END)
           AS counterparties
FROM investigation.transactions
WHERE (from_account = %(a)s OR to_account = %(a)s) AND ts BETWEEN %(s)s AND %(e)s
"""


# The reason the monitoring rule gives for one account in one window. The two indexes on
# (from_account, ts) and (to_account, ts) make this a quick lookup, not a scan of every row.
def reason_for(conn: psycopg.Connection, account: str, window: Window) -> str:
    start, end = window
    stats = conn.execute(STATS_SQL, {"a": account, "s": start, "e": end}).fetchone()
    return rule_reason(stats[0], stats[1])


# A check for pick_clean_partner: does an account get `reason` in `window`? It is built here,
# outside the loop in main(), because a lambda written inside a loop can catch the wrong loop
# values (ruff rule B023).
def has_reason(conn: psycopg.Connection, window: Window, reason: str) -> Callable[[str], bool]:
    return lambda account: reason_for(conn, account, window) == reason


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", type=int, default=60)
    parser.add_argument("--final", type=int, default=150)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--out", type=Path, default=Path("evals/cases"))
    args = parser.parse_args()
    # Half the alerts are laundering (positives), half are not (negatives).
    rng = random.Random(args.seed)
    per_class = (args.dev + args.final) // 2

    with psycopg.connect(get_settings().database_url) as conn:
        # 1) Group the attempt rows by attempt: its typology, its edges and its timestamps.
        attempts: dict[int, dict] = {}
        for attempt_id, typology, source, target, ts in conn.execute(ATTEMPTS_SQL):
            item = attempts.setdefault(
                attempt_id, {"typology": Typology(typology), "edges": [], "times": []}
            )
            item["edges"].append((source, target))
            item["times"].append(ts)
        print(f"{len(attempts)} complete laundering attempts to choose from")

        # Windows must stay inside the loaded data: from midnight on its first day to midnight
        # after its last day.
        first_ts, last_ts = conn.execute(DATA_RANGE_SQL).fetchone()
        data_start, data_end = day_start(first_ts), day_start(last_ts) + DAY

        # 2) Positives: pick attempts in random order, one alert on each attempt's central account.
        # `used` makes sure no account gets two alerts. The window is whole days: the day before
        # the attempt's first transaction to the day after its last one. The reason is worked out
        # now, so the clean partner in step 3 can be made to match it.
        positives, used = [], set()
        for item in rng.sample(list(attempts.values()), len(attempts)):
            account = central_account(item["edges"], item["typology"])
            if account in used:
                continue
            used.add(account)
            window = attempt_window(item["times"], data_start, data_end)
            reason = reason_for(conn, account, window)
            positives.append((account, window, True, item["typology"], reason))
            if len(positives) == per_class:
                break

        # 3) Negatives: one per positive, in the same order. Each copies its positive's window and
        # reason, on a clean account that was active on a day inside the window and that the
        # rule would give the same reason. Without the reason check, clean alerts were mostly
        # "high_velocity" and laundering ones mostly "unusual_activity", a give-away.
        conn.execute(DIRTY_SQL)
        active_by_day: dict = defaultdict(list)
        for day, account in conn.execute(ACTIVE_CLEAN_SQL):
            active_by_day[day].append(account)
        negatives = []
        for _, window, _, _, reason in positives:
            fits = has_reason(conn, window, reason)
            account = pick_clean_partner(window, active_by_day, used, rng, fits)
            if account is None:
                raise SystemExit(f"No active clean account with reason {reason} in window {window}")
            used.add(account)
            negatives.append((account, window, False, None, reason))

        # 4) Split. The final set (held out, run once at the very end) gets the first positives and
        # negatives; the dev set (for tuning) gets the rest. No alert is in both. Because
        # negatives[i] copies the window of positives[i], each pair lands in the same split.
        half_final = args.final // 2
        splits = {
            "final": positives[:half_final] + negatives[:half_final],
            "dev": positives[half_final:] + negatives[half_final:],
        }

        # 5) Write the alerts. Each alert goes to TWO tables: investigation.alerts (what agents see:
        # no label) and eval.alert_truth (the answer, for scoring only).
        conn.execute("TRUNCATE investigation.alerts, eval.alert_truth")
        args.out.mkdir(parents=True, exist_ok=True)
        for split, cases in splits.items():
            # Shuffle, so positives and negatives are mixed, and the alert ID does not give away the
            # answer.
            rng.shuffle(cases)
            lines = []
            for i, case in enumerate(cases, start=1):
                account, (start, end), is_laundering, typology, reason = case
                alert_id = f"{split.upper()}-{i:03d}"
                conn.execute(
                    "INSERT INTO investigation.alerts "
                    "(alert_id, account_id, window_start, window_end, reason) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (alert_id, account, start, end, reason),
                )
                truth = typology.value if typology else None
                conn.execute(
                    "INSERT INTO eval.alert_truth (alert_id, split, is_laundering, typology) "
                    "VALUES (%s, %s, %s, %s)",
                    (alert_id, split, is_laundering, truth),
                )
                lines.append(json.dumps({"alert_id": alert_id, "account_id": account}))
            (args.out / f"{split}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"{split}: {len(cases)} alerts")


if __name__ == "__main__":
    main()
