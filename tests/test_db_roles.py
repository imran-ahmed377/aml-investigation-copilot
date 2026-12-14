"""The label firewall, checked against a real database (CI runs these).

If any of these fail, agents could read the answers and every eval number would be
meaningless.
"""

import os

import psycopg
import pytest

# Mark every test in this file as a database test: they are skipped without DATABASE_URL
# (see conftest.py).
pytestmark = pytest.mark.db


# Connect as agent_reader, the role the MCP servers use.
def agent_conn():
    return psycopg.connect(os.environ["AGENT_DATABASE_URL"], autocommit=True)


# The agents' role must get "permission denied" on the eval schema...
def test_agent_reader_cannot_read_labels():
    with agent_conn() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM eval.transaction_labels LIMIT 1")


def test_agent_reader_cannot_read_alert_truth():
    with agent_conn() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM eval.alert_truth LIMIT 1")


# ...but must still be able to read the data it needs.
def test_agent_reader_can_read_transactions():
    with agent_conn() as conn:
        conn.execute("SELECT count(*) FROM investigation.transactions").fetchone()


# And it must not be able to write anything.
def test_agent_reader_cannot_write():
    with agent_conn() as conn, pytest.raises(psycopg.errors.Error):
        conn.execute(
            "INSERT INTO investigation.alerts (alert_id, account_id, window_start, window_end,"
            " reason) VALUES ('x', 'y', now(), now(), 'z')"
        )
