"""The API end to end with fake agents: start a case, wait for the pause, decide."""

import time

import pytest
from fastapi.testclient import TestClient

from copilot.api.main import app
from copilot.config import get_settings


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("REAL_AGENTS", "none")
    monkeypatch.setenv("CHECKPOINTER", "memory")
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody:nothing@127.0.0.1:1/none")
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()


def wait_for(client, case_id, predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        case = client.get(f"/cases/{case_id}").json()
        if predicate(case):
            return case
        time.sleep(0.05)
    raise AssertionError(f"timed out; last state: {case}")


def test_case_flow(client):
    alerts = client.get("/alerts").json()
    assert alerts, "falls back to the sample alerts without a database"

    case_id = client.post("/cases", json=alerts[0]).json()["case_id"]
    case = wait_for(client, case_id, lambda c: c["awaiting_decision"])
    assert case["status"] == "awaiting_decision"
    assert case["draft"]["recommendation"] == "escalate"
    assert case["ledger"]

    response = client.post(f"/cases/{case_id}/decision", json={"action": "close", "note": "ok"})
    assert response.status_code == 202
    case = wait_for(client, case_id, lambda c: c["status"] == "closed")
    assert case["decision"]["action"] == "close"


def test_deciding_a_case_that_is_not_paused_is_refused(client):
    assert client.post("/cases/nope/decision", json={"action": "close"}).status_code == 404
