"""FastAPI backend: start a case, watch it, and record the human decision.

    POST /cases                    start an investigation for an alert
    GET  /cases/{case_id}          the case so far: events, ledger, draft, review, status
    POST /cases/{case_id}/decision resume a paused case with the investigator's decision
    GET  /alerts                   the alert queue (sample alerts when there is no database)

Runs are driven in background tasks; the UI polls GET /cases/{case_id}.
TODO(week 5): stream events with server-sent events instead of polling.
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from fastapi import FastAPI, HTTPException
from langgraph.types import Command
from psycopg.rows import dict_row
from pydantic import BaseModel

from copilot.agents.registry import make_nodes
from copilot.config import get_settings
from copilot.graph.build import build_graph
from copilot.graph.checkpoint import make_serializer, memory_checkpointer
from copilot.samples import load_sample_alerts
from copilot.schemas import Alert, CaseReport, Decision, LedgerEntry, ReviewVerdict


class CaseCreated(BaseModel):
    case_id: str


class CaseView(BaseModel):
    case_id: str
    alert: Alert
    status: str
    awaiting_decision: bool
    error: str | None = None
    events: list[str]
    ledger: list[LedgerEntry]
    draft: CaseReport | None = None
    review: ReviewVerdict | None = None
    decision: Decision | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    nodes = await make_nodes(settings.real_agent_set(), settings)
    app.state.tasks = {}
    app.state.errors = {}
    limits = {
        "max_steps": settings.max_steps_per_case,
        "max_review_rounds": settings.max_review_rounds,
    }
    if settings.checkpointer == "postgres":
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        async with AsyncPostgresSaver.from_conn_string(
            settings.database_url, serde=make_serializer()
        ) as saver:
            await saver.setup()
            app.state.graph = build_graph(nodes, checkpointer=saver, **limits)
            yield
    else:
        app.state.graph = build_graph(nodes, checkpointer=memory_checkpointer(), **limits)
        yield


app = FastAPI(title="AML investigation copilot", lifespan=lifespan)


def _config(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


async def _drive(case_id: str, payload: Any) -> None:
    try:
        await app.state.graph.ainvoke(payload, _config(case_id))
    except Exception as exc:  # shown to the user in GET /cases/{case_id}
        app.state.errors[case_id] = f"{type(exc).__name__}: {exc}"


def _start(case_id: str, payload: Any) -> None:
    app.state.errors.pop(case_id, None)
    app.state.tasks[case_id] = asyncio.create_task(_drive(case_id, payload))


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/alerts")
async def list_alerts() -> list[Alert]:
    """Alerts from the database if it is reachable and loaded, otherwise the samples."""
    try:
        async with await psycopg.AsyncConnection.connect(
            get_settings().database_url, row_factory=dict_row, connect_timeout=2
        ) as conn:
            cursor = await conn.execute(
                "SELECT alert_id, account_id, window_start, window_end, reason "
                "FROM investigation.alerts ORDER BY alert_id LIMIT 200"
            )
            rows = await cursor.fetchall()
        if rows:
            return [Alert.model_validate(row) for row in rows]
    except psycopg.Error:
        pass
    return load_sample_alerts()


@app.post("/cases", status_code=201)
async def start_case(alert: Alert) -> CaseCreated:
    case_id = f"case-{uuid.uuid4().hex[:8]}"
    _start(case_id, {"alert": alert, "status": "running", "events": [f"alert {alert.alert_id}"]})
    return CaseCreated(case_id=case_id)


@app.get("/cases/{case_id}")
async def get_case(case_id: str) -> CaseView:
    snapshot = await app.state.graph.aget_state(_config(case_id))
    values = snapshot.values
    if not values:
        raise HTTPException(status_code=404, detail="Unknown case")
    awaiting = bool(snapshot.interrupts)
    error = app.state.errors.get(case_id)
    status = (
        "error" if error else "awaiting_decision" if awaiting else values.get("status", "running")
    )
    return CaseView(
        case_id=case_id,
        alert=values["alert"],
        status=status,
        awaiting_decision=awaiting,
        error=error,
        events=values.get("events", []),
        ledger=values.get("ledger", []),
        draft=values.get("draft"),
        review=values.get("review"),
        decision=values.get("decision"),
    )


@app.post("/cases/{case_id}/decision", status_code=202)
async def decide(case_id: str, decision: Decision) -> dict[str, str]:
    snapshot = await app.state.graph.aget_state(_config(case_id))
    if not snapshot.values:
        raise HTTPException(status_code=404, detail="Unknown case")
    if not snapshot.interrupts:
        raise HTTPException(status_code=409, detail="This case is not waiting for a decision")
    # TODO(week 5): also write the decision to ops.decisions for the audit trail.
    _start(case_id, Command(resume=decision.model_dump()))
    return {"case_id": case_id, "status": "resuming"}
