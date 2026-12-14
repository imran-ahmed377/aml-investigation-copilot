# conftest.py is loaded by pytest before any test. Fixtures defined here can be used by every
# test file just by naming them as a test's argument (e.g. `def test_x(suspicious_alert):`).
from __future__ import annotations

import os
from datetime import datetime

import pytest

from copilot.schemas import Alert

# get_settings() exports .env into os.environ, so LANGSMITH_TRACING=true in a developer's .env
# would send the test runs to LangSmith. Tests do not trace unless the shell itself asks to.
os.environ.setdefault("LANGSMITH_TRACING", "false")


# A pytest "hook": pytest calls it after it has found all the tests. Tests marked as
# database tests (pytest.mark.db) are skipped when there is no database to run them against.
def pytest_collection_modifyitems(config, items):
    """Database tests run only when DATABASE_URL points at an initialised Postgres."""
    if os.environ.get("DATABASE_URL"):
        return
    skip = pytest.mark.skip(reason="set DATABASE_URL to run database tests")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)


# Two ready-made alerts. The fake agents treat "fan_out" in the reason as suspicious, and
# "payroll_spike" as normal, so one should be escalated and the other closed.
@pytest.fixture
def suspicious_alert() -> Alert:
    return Alert(
        alert_id="T-001",
        account_id="011-8000A1B2C",
        window_start=datetime(2022, 9, 1),
        window_end=datetime(2022, 9, 3),
        reason="fan_out_burst",
    )


@pytest.fixture
def normal_alert() -> Alert:
    return Alert(
        alert_id="T-002",
        account_id="001-80021C3D4",
        window_start=datetime(2022, 9, 1),
        window_end=datetime(2022, 9, 8),
        reason="payroll_spike",
    )
