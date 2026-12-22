"""Load IBM HI-Small into Postgres. Labels go to the eval schema, never to investigation.

    python scripts/load_ibm_data.py --trans data/raw/HI-Small_Trans.csv \
        --patterns data/raw/HI-Small_Patterns.txt [--limit 200000] [--before 2022-09-11]

Transactions from --before on are left out (default: the end of normal activity, see
copilot.data.ibm.NORMAL_DATA_ENDS), so no date gives the answer away.

Uses the owner role (DATABASE_URL). Safe to re-run: it truncates the tables first.
"""

from __future__ import annotations

import argparse
import csv
import time
from datetime import datetime
from pathlib import Path

import psycopg

from copilot.config import get_settings
from copilot.data.ibm import NORMAL_DATA_ENDS, parse_patterns, parse_txn_row

# The columns we fill in investigation.transactions. The label is NOT one of them: labels go
# to the eval schema, which the agents cannot read.
TXN_COLUMNS = (
    "txn_id, ts, from_account, to_account, amount_paid, payment_currency, "
    "amount_received, receiving_currency, payment_format"
)


def load_transactions(
    conn: psycopg.Connection, path: Path, limit: int | None, before: datetime
) -> int:
    """One pass over the CSV. Labels are kept aside (only about 0.1% are positive) and
    written to the eval schema afterwards: one connection can run only one COPY at a time.
    Rows at or after `before` are left out. Returns how many rows were loaded."""
    # laundering_ids: the IDs of the transactions labelled as laundering, saved for later.
    count = skipped = 0
    laundering_ids: list[int] = []
    # COPY streams rows into Postgres much faster than one INSERT per row, which matters for
    # 5 million rows. The parenthesised `with` opens the file, a cursor and the COPY together.
    with (
        path.open(newline="", encoding="utf-8") as handle,
        conn.cursor() as cur,
        cur.copy(f"COPY investigation.transactions ({TXN_COLUMNS}) FROM STDIN") as copy,
    ):
        reader = csv.reader(handle)
        next(reader)  # header
        # The IBM files have no transaction ID, so we number the rows 1, 2, 3, ... ourselves.
        # Skipped rows still use up their number, so a txn_id is always the CSV row number.
        for txn_id, fields in enumerate(reader, start=1):
            row = parse_txn_row(fields)
            # Leave out the days after normal activity ends (and their labels with them).
            if row.ts >= before:
                skipped += 1
                continue
            copy.write_row(
                (
                    txn_id,
                    row.ts,
                    row.from_account,
                    row.to_account,
                    row.amount_paid,
                    row.payment_currency,
                    row.amount_received,
                    row.receiving_currency,
                    row.payment_format,
                )
            )
            # Remember the label, but keep it out of the COPY: only the transaction goes in.
            if row.is_laundering:
                laundering_ids.append(txn_id)
            count += 1
            # --limit reads only the first N rows: handy for a quick test on a small database.
            if limit and txn_id >= limit:
                break
            if txn_id % 500_000 == 0:
                print(f"  {txn_id:,} transactions")
    # Now write the labels: first mark every transaction as "not laundering", then flip the few
    # laundering ones to true. Two set-based statements are faster than millions of inserts.
    conn.execute(
        "INSERT INTO eval.transaction_labels (txn_id, is_laundering) "
        "SELECT txn_id, false FROM investigation.transactions"
    )
    conn.execute(
        "UPDATE eval.transaction_labels SET is_laundering = true WHERE txn_id = ANY(%s)",
        (laundering_ids,),
    )
    print(f"  {len(laundering_ids):,} labelled as laundering")
    print(f"  {skipped:,} left out: on or after {before:%Y-%m-%d %H:%M}")
    return count


# Every account that appears in a transaction, as sender or receiver, becomes one row in
# investigation.accounts. UNION (not UNION ALL) removes duplicates. The bank ID is the part
# before the "-" and the account number the part after it.
def load_accounts(conn: psycopg.Connection) -> None:
    conn.execute(
        """
        INSERT INTO investigation.accounts (account_id, bank_id, account_number)
        SELECT account_id, split_part(account_id, '-', 1), split_part(account_id, '-', 2)
        FROM (
            SELECT from_account AS account_id FROM investigation.transactions
            UNION
            SELECT to_account FROM investigation.transactions
        ) accounts
        """
    )


# Load the laundering attempts (the answers for the evals) into the eval schema.
def load_patterns(conn: psycopg.Connection, path: Path) -> tuple[int, int]:
    # Read the pattern file. A temporary table then holds its rows for this load only
    # (ON COMMIT DROP deletes it at the end of the transaction). amount_paid has the same
    # 8 decimal places as investigation.transactions, so the match below compares exact amounts.
    attempts = parse_patterns(path.read_text(encoding="utf-8").splitlines())
    conn.execute(
        """
        CREATE TEMP TABLE pattern_rows (
            attempt_id INTEGER, ts TIMESTAMP, from_account TEXT, to_account TEXT,
            amount_paid NUMERIC(24, 8), payment_currency TEXT, payment_format TEXT
        ) ON COMMIT DROP
        """
    )
    # COPY the attempts, then all their rows into the temporary table.
    with conn.cursor() as cur:
        with cur.copy(
            "COPY eval.laundering_attempts (attempt_id, typology, description, n_rows) FROM STDIN"
        ) as copy:
            # n_rows lets build_alerts.py tell complete attempts from ones cut by --before.
            for attempt in attempts:
                copy.write_row(
                    (
                        attempt.attempt_id,
                        attempt.typology.value,
                        attempt.description,
                        len(attempt.rows),
                    )
                )
        with cur.copy("COPY pattern_rows FROM STDIN") as copy:
            for attempt in attempts:
                for r in attempt.rows:
                    copy.write_row(
                        (
                            attempt.attempt_id,
                            r.ts,
                            r.from_account,
                            r.to_account,
                            r.amount_paid,
                            r.payment_currency,
                            r.payment_format,
                        )
                    )
    # Pattern rows carry no transaction ID, so match them on their contents.
    matched = conn.execute(
        """
        INSERT INTO eval.attempt_transactions (attempt_id, txn_id)
        SELECT DISTINCT p.attempt_id, t.txn_id
        FROM pattern_rows p
        JOIN investigation.transactions t
          ON t.from_account = p.from_account AND t.ts = p.ts AND t.to_account = p.to_account
         AND t.amount_paid = p.amount_paid AND t.payment_currency = p.payment_currency
         AND t.payment_format = p.payment_format
        ON CONFLICT DO NOTHING
        """
    ).rowcount
    return len(attempts), matched


# Read the options, then run every step in ONE transaction: if any step fails, nothing is
# saved, so the database is never left half loaded.
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trans", type=Path, required=True)
    parser.add_argument("--patterns", type=Path)
    parser.add_argument("--limit", type=int, help="Read only the first N transactions")
    parser.add_argument(
        "--before",
        type=datetime.fromisoformat,
        default=NORMAL_DATA_ENDS,
        help="Leave out transactions at or after this time (default: %(default)s)",
    )
    args = parser.parse_args()

    started = time.perf_counter()
    with psycopg.connect(get_settings().database_url) as conn:
        # TRUNCATE empties the tables first, so running the script twice does not duplicate data.
        conn.execute(
            "TRUNCATE investigation.transactions, investigation.accounts, eval.transaction_labels,"
            " eval.attempt_transactions, eval.laundering_attempts"
        )
        n = load_transactions(conn, args.trans, args.limit, args.before)
        print(f"Loaded {n:,} transactions")
        load_accounts(conn)
        if args.patterns:
            attempts, matched = load_patterns(conn, args.patterns)
            print(f"Loaded {attempts:,} laundering attempts, {matched:,} transactions matched")
        # ANALYZE updates Postgres's statistics, so it picks fast query plans for the new data.
        conn.execute("ANALYZE investigation.transactions")
    print(f"Done in {time.perf_counter() - started:.0f}s")


if __name__ == "__main__":
    main()
