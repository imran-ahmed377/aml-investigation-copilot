"""Generate synthetic customer profiles and the watchlist.

    python scripts/generate_profiles.py [--mismatch-share 0.03] [--watchlist 300] [--seed 7]

- One profile per account, with an expected monthly volume close to its real activity,
  except for a small share where the declared volume is far too low (a red flag to find).
  Volumes are in US dollars: every payment is converted at a rate taken from the data's own
  cross-currency payments, then added up.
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

# US dollars per unit of each currency, read from the data itself. In a payment from currency X
# to US dollars, amount_received / amount_paid is the dollars one X bought; payments the other
# way give the same rate turned around. The median of all of them ignores the odd values that
# tiny amounts rounded to cents give. Every currency in HI-Small has at least 800 such payments.
RATES_SQL = """
WITH pairs AS (
    SELECT payment_currency AS currency, amount_received / amount_paid AS usd_per_unit
    FROM investigation.transactions
    WHERE receiving_currency = 'US Dollar' AND payment_currency <> 'US Dollar'
      AND amount_paid > 0
    UNION ALL
    SELECT receiving_currency, amount_paid / amount_received
    FROM investigation.transactions
    WHERE payment_currency = 'US Dollar' AND receiving_currency <> 'US Dollar'
      AND amount_received > 0
)
SELECT currency, percentile_cont(0.5) WITHIN GROUP (ORDER BY usd_per_unit) AS usd_per_unit
FROM pairs
GROUP BY currency
"""

# Every currency money is paid in. Each one needs a rate, or its payments would be lost.
CURRENCIES_SQL = "SELECT DISTINCT payment_currency FROM investigation.transactions"

# Outgoing total per account in US dollars, scaled to a month over the dataset's whole time span.
# Each payment is converted with its currency's rate before adding up: adding rupees, yen and
# dollars as if they were one unit made some volumes billions too big. The rates arrive as two
# lists (currencies and rates); unnest turns them back into a small table to join on. ORDER BY
# fixes the order the accounts come in: profiles are handed out in that order from a seeded
# random source, so without it a new query plan could give every account a different profile.
ACTIVITY_SQL = """
WITH span AS (
    SELECT greatest(extract(epoch FROM (max(ts) - min(ts))) / 86400.0, 1.0) AS days
    FROM investigation.transactions
),
rates AS (
    SELECT * FROM unnest(%(currencies)s::text[], %(rates)s::numeric[]) AS r(currency, usd_per_unit)
)
SELECT a.account_id, coalesce(sum(t.amount_paid * r.usd_per_unit), 0) AS total_out_usd, span.days
FROM investigation.accounts a
CROSS JOIN span
LEFT JOIN investigation.transactions t ON t.from_account = a.account_id
LEFT JOIN rates r ON r.currency = t.payment_currency
GROUP BY a.account_id, span.days
ORDER BY a.account_id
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
        # Work out the exchange rates and show them, so a strange one is easy to spot. Stop if a
        # currency has none: its payments would silently drop out of every volume.
        rates = {currency: float(rate) for currency, rate in conn.execute(RATES_SQL)}
        rates["US Dollar"] = 1.0
        currencies = {currency for (currency,) in conn.execute(CURRENCIES_SQL)}
        if missing := sorted(currencies - set(rates)):
            raise SystemExit(f"No US dollar rate for {missing}: no payments pair them with USD")
        print("US dollars per unit:")
        for currency, rate in sorted(rates.items(), key=lambda item: -item[1]):
            print(f"  {currency:<18} {rate:>12,.6f}")

        # Read each account's activity in US dollars, then empty the two tables (so a re-run
        # starts clean).
        params = {"currencies": list(rates), "rates": list(rates.values())}
        activity = conn.execute(ACTIVITY_SQL, params).fetchall()
        conn.execute("TRUNCATE investigation.customers, investigation.watchlist")
        names: list[str] = []
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY investigation.customers (account_id, full_name, country, occupation, "
                "expected_monthly_volume, risk_rating, onboarded_on) FROM STDIN"
            ) as copy,
        ):
            # One profile per account. The monthly volume is the account's total outgoing money in
            # US dollars, scaled to 30 days. A small random share of accounts gets a false (too
            # low) declared volume.
            for account_id, total_out_usd, days in activity:
                name = fake.name()
                names.append(name)
                monthly = float(total_out_usd) * 30.0 / float(days)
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
