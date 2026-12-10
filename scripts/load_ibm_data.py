"""Load IBM HI-Small into Postgres. Labels go to the eval schema, never to investigation.

    python scripts/load_ibm_data.py --trans data/raw/HI-Small_Trans.csv \
        --patterns data/raw/HI-Small_Patterns.txt [--limit 200000]

Uses the owner role (DATABASE_URL). Safe to re-run: it truncates the tables first.
"""

from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

import psycopg

from copilot.config import get_settings
from copilot.data.ibm import parse_patterns, parse_txn_row

TXN_COLUMNS = (
    "txn_id, ts, from_account, to_account, amount_paid, payment_currency, "
    "amount_received, receiving_currency, payment_format"
)


def load_transactions(conn: psycopg.Connection, path: Path, limit: int | None) -> int:
    """One pass over the CSV. Labels are kept aside (only about 0.1% are positive) and
    written to the eval schema afterwards: one connection can run only one COPY at a time."""
    count = 0
    laundering_ids: list[int] = []
    with (
        path.open(newline="", encoding="utf-8") as handle,
        conn.cursor() as cur,
        cur.copy(f"COPY investigation.transactions ({TXN_COLUMNS}) FROM STDIN") as copy,
    ):
        reader = csv.reader(handle)
        next(reader)  # header
        for txn_id, fields in enumerate(reader, start=1):
            row = parse_txn_row(fields)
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
            if row.is_laundering:
                laundering_ids.append(txn_id)
            count = txn_id
            if limit and txn_id >= limit:
                break
            if txn_id % 500_000 == 0:
                print(f"  {txn_id:,} transactions")
    conn.execute(
        "INSERT INTO eval.transaction_labels (txn_id, is_laundering) "
        "SELECT txn_id, false FROM investigation.transactions"
    )
    conn.execute(
        "UPDATE eval.transaction_labels SET is_laundering = true WHERE txn_id = ANY(%s)",
        (laundering_ids,),
    )
    print(f"  {len(laundering_ids):,} labelled as laundering")
    return count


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


def load_patterns(conn: psycopg.Connection, path: Path) -> tuple[int, int]:
    attempts = parse_patterns(path.read_text(encoding="utf-8").splitlines())
    conn.execute(
        """
        CREATE TEMP TABLE pattern_rows (
            attempt_id INTEGER, ts TIMESTAMP, from_account TEXT, to_account TEXT,
            amount_paid NUMERIC(24, 2), payment_currency TEXT, payment_format TEXT
        ) ON COMMIT DROP
        """
    )
    with conn.cursor() as cur:
        with cur.copy(
            "COPY eval.laundering_attempts (attempt_id, typology, description) FROM STDIN"
        ) as copy:
            for attempt in attempts:
                copy.write_row((attempt.attempt_id, attempt.typology.value, attempt.description))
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trans", type=Path, required=True)
    parser.add_argument("--patterns", type=Path)
    parser.add_argument("--limit", type=int, help="Load only the first N transactions")
    args = parser.parse_args()

    started = time.perf_counter()
    with psycopg.connect(get_settings().database_url) as conn:
        conn.execute(
            "TRUNCATE investigation.transactions, investigation.accounts, eval.transaction_labels,"
            " eval.attempt_transactions, eval.laundering_attempts"
        )
        n = load_transactions(conn, args.trans, args.limit)
        print(f"Loaded {n:,} transactions")
        load_accounts(conn)
        if args.patterns:
            attempts, matched = load_patterns(conn, args.patterns)
            print(f"Loaded {attempts:,} laundering attempts, {matched:,} transactions matched")
        conn.execute("ANALYZE investigation.transactions")
    print(f"Done in {time.perf_counter() - started:.0f}s")


if __name__ == "__main__":
    main()
