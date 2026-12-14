"""Generate synthetic customer profiles and the watchlist.

    python scripts/generate_profiles.py [--mismatch-share 0.03] [--watchlist 300] [--seed 7]

- One profile per account, with an expected monthly volume close to its real activity,
  except for a small share where the declared volume is far too low (a red flag to find).
- A watchlist of invented names, plus near-miss spellings of some customers' names,
  so fuzzy matching has something to catch and something to reject.
"""

from __future__ import annotations

import argparse
import random

import psycopg
from faker import Faker

from copilot.config import get_settings
from copilot.data.synthetic import make_profile, near_miss

# Outgoing total per account, scaled to a month over the dataset's whole time span.
# Currencies are mixed: good enough for a synthetic profile.
ACTIVITY_SQL = """
WITH span AS (
    SELECT greatest(extract(epoch FROM (max(ts) - min(ts))) / 86400.0, 1.0) AS days
    FROM investigation.transactions
)
SELECT a.account_id, coalesce(sum(t.amount_paid), 0) AS total_out, span.days
FROM investigation.accounts a
CROSS JOIN span
LEFT JOIN investigation.transactions t ON t.from_account = a.account_id
GROUP BY a.account_id, span.days
"""


# Options: how many profiles get a false declared volume, how big the watchlist is, how many
# near-miss names to plant, and the random seed (same seed = same data).
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mismatch-share", type=float, default=0.03)
    parser.add_argument("--watchlist", type=int, default=300, help="Invented watchlist entries")
    parser.add_argument("--near-misses", type=int, default=50, help="Customers to plant")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    # Both random sources are seeded, so the generated data is the same on every run.
    # Faker makes realistic fake names; "en_CA" gives Canadian-style names.
    rng = random.Random(args.seed)
    fake = Faker("en_CA")
    fake.seed_instance(args.seed)

    with psycopg.connect(get_settings().database_url) as conn:
        # Read each account's activity, then empty the two tables (so a re-run starts clean).
        activity = conn.execute(ACTIVITY_SQL).fetchall()
        conn.execute("TRUNCATE investigation.customers, investigation.watchlist")
        names: list[str] = []
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY investigation.customers (account_id, full_name, country, occupation, "
                "expected_monthly_volume, risk_rating, onboarded_on) FROM STDIN"
            ) as copy,
        ):
            # One profile per account. The monthly volume is the account's total outgoing money
            # scaled to
            # 30 days. A small random share of accounts gets a false (too low) declared volume.
            for account_id, total_out, days in activity:
                name = fake.name()
                names.append(name)
                monthly = float(total_out) * 30.0 / float(days)
                profile = make_profile(
                    name, account_id, monthly, rng, mismatch=rng.random() < args.mismatch_share
                )
                copy.write_row(
                    (
                        profile["account_id"],
                        profile["full_name"],
                        profile["country"],
                        profile["occupation"],
                        profile["expected_monthly_volume"],
                        profile["risk_rating"],
                        profile["onboarded_on"],
                    )
                )
        print(f"Generated {len(names):,} customer profiles")

        # The watchlist: invented names that should NOT match anyone, plus near-miss spellings of
        # real
        # customer names (IDs "WL-P...") that SHOULD match. Screening must catch the second kind
        # without flagging the first.
        entries = [(f"WL-{i:04d}", fake.name(), [], fake.country()) for i in range(args.watchlist)]
        for i, name in enumerate(rng.sample(names, min(args.near_misses, len(names)))):
            entries.append((f"WL-P{i:03d}", near_miss(name, rng), [], "Canada"))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO investigation.watchlist (entry_id, name, aliases, country, program) "
                "VALUES (%s, %s, %s, %s, 'synthetic')",
                entries,
            )
        print(f"Watchlist: {len(entries)} entries ({args.near_misses} planted near misses)")


if __name__ == "__main__":
    main()
