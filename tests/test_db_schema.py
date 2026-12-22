"""The database schema, checked against a real Postgres. CI runs these with the label-firewall
tests; locally they run with `make test-db` (skipped unless DATABASE_URL is set)."""

import os
from decimal import Decimal

import psycopg
import pytest

# The "db" marker: these tests need a running Postgres initialised from db/init.
pytestmark = pytest.mark.db


# Amounts must keep Bitcoin's decimals. HI-Small has Bitcoin amounts with up to 6 decimal places;
# a column with only 2 would store 0.281983 as 0.28 and 0.000123 as 0.00. The test writes one row
# as the owner, reads the amounts back, then rolls back, so it leaves no data behind.
def test_amounts_keep_bitcoin_decimals():
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        try:
            stored = conn.execute(
                """
                INSERT INTO investigation.transactions (txn_id, ts, from_account, to_account,
                    amount_paid, payment_currency, amount_received, receiving_currency,
                    payment_format)
                VALUES (-1, '2022-09-01 00:00', 'test-a', 'test-b',
                    0.000123, 'Bitcoin', 0.281983, 'Bitcoin', 'Bitcoin')
                RETURNING amount_paid, amount_received
                """
            ).fetchone()
        finally:
            conn.rollback()
    assert stored == (Decimal("0.000123"), Decimal("0.281983"))
