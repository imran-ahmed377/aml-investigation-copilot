"""Build the alert queue from the loaded data.

    python scripts/build_alerts.py --dev 60 --final 150 [--seed 11]

Positives: one alert per laundering attempt, on the attempt's central account.
Hard negatives: busy accounts that never touch a laundering transaction.
Every alert's `reason` comes from the same rule (copilot.data.alerts.rule_reason), so
it never gives the label away.

Writes investigation.alerts (what agents see) and eval.alert_truth (what scoring sees),
and exports evals/cases/{dev,final}.jsonl. Run as the owner role (DATABASE_URL).
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import timedelta
from pathlib import Path

import psycopg

from copilot.config import get_settings
from copilot.data.alerts import central_account, rule_reason
from copilot.schemas import Typology

ATTEMPTS_SQL = """
SELECT a.attempt_id, a.typology, t.from_account, t.to_account, t.ts
FROM eval.laundering_attempts a
JOIN eval.attempt_transactions atx USING (attempt_id)
JOIN investigation.transactions t USING (txn_id)
ORDER BY a.attempt_id, t.ts
"""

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

BUSY_CLEAN_SQL = """
SELECT from_account AS account_id, date_trunc('day', ts) AS day
FROM investigation.transactions
WHERE from_account NOT IN (SELECT account_id FROM dirty)
GROUP BY 1, 2
HAVING count(DISTINCT to_account) >= 5
ORDER BY count(*) DESC
LIMIT %(pool)s
"""

STATS_SQL = """
SELECT count(*) AS transactions,
       count(DISTINCT CASE WHEN from_account = %(a)s THEN to_account ELSE from_account END)
           AS counterparties
FROM investigation.transactions
WHERE (from_account = %(a)s OR to_account = %(a)s) AND ts BETWEEN %(s)s AND %(e)s
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", type=int, default=60)
    parser.add_argument("--final", type=int, default=150)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--out", type=Path, default=Path("evals/cases"))
    args = parser.parse_args()
    rng = random.Random(args.seed)
    per_class = (args.dev + args.final) // 2

    with psycopg.connect(get_settings().database_url) as conn:
        attempts: dict[int, dict] = {}
        for attempt_id, typology, source, target, ts in conn.execute(ATTEMPTS_SQL):
            item = attempts.setdefault(
                attempt_id, {"typology": Typology(typology), "edges": [], "times": []}
            )
            item["edges"].append((source, target))
            item["times"].append(ts)

        positives, used = [], set()
        for item in rng.sample(list(attempts.values()), len(attempts)):
            account = central_account(item["edges"], item["typology"])
            if account in used:
                continue
            used.add(account)
            window = (
                min(item["times"]) - timedelta(days=1),
                max(item["times"]) + timedelta(days=1),
            )
            positives.append((account, window, True, item["typology"]))
            if len(positives) == per_class:
                break

        conn.execute(DIRTY_SQL)
        pool = conn.execute(BUSY_CLEAN_SQL, {"pool": per_class * 5}).fetchall()
        negatives = []
        for account, day in rng.sample(pool, len(pool)):
            if account in used:
                continue
            used.add(account)
            negatives.append((account, (day, day + timedelta(days=1)), False, None))
            if len(negatives) == per_class:
                break

        half_final = args.final // 2
        splits = {
            "final": positives[:half_final] + negatives[:half_final],
            "dev": positives[half_final:] + negatives[half_final:],
        }

        conn.execute("TRUNCATE investigation.alerts, eval.alert_truth")
        args.out.mkdir(parents=True, exist_ok=True)
        for split, cases in splits.items():
            rng.shuffle(cases)
            lines = []
            for i, (account, (start, end), is_laundering, typology) in enumerate(cases, start=1):
                alert_id = f"{split.upper()}-{i:03d}"
                stats = conn.execute(STATS_SQL, {"a": account, "s": start, "e": end}).fetchone()
                reason = rule_reason(stats[0], stats[1])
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
