"""Command line.

python -m copilot.cli dry-run [--alert SMP-004] [--decision close]
    One sample alert end to end with fake agents: no API key, no database.
    The fastest way to see the orchestration: parallel specialists, the ledger
    filling up, the reviewer sending a draft back, the pause for a human.

python -m copilot.cli run DEV-001 [--real orchestrator,transaction_analyst]
    One alert from the database, with the agents you name on real models
    (default: REAL_AGENTS from .env). Real specialists need their MCP servers up.
"""

from __future__ import annotations

import argparse
import asyncio
import uuid
from typing import Any

import psycopg
from langgraph.types import Command
from psycopg.rows import dict_row

from copilot.agents.registry import make_nodes
from copilot.config import get_settings, parse_agent_list
from copilot.graph.build import build_graph
from copilot.samples import load_sample_alerts
from copilot.schemas import Alert


def _print_update(chunk: dict[str, Any]) -> None:
    for node, update in chunk.items():
        if node == "__interrupt__":
            print("  -- paused for human review --")
            continue
        for line in (update or {}).get("events", []):
            print(f"  {line}")


def load_db_alert(alert_id: str) -> Alert:
    with psycopg.connect(get_settings().database_url, row_factory=dict_row) as conn:
        row = conn.execute(
            "SELECT alert_id, account_id, window_start, window_end, reason "
            "FROM investigation.alerts WHERE alert_id = %s",
            (alert_id,),
        ).fetchone()
    if row is None:
        raise SystemExit(f"No alert {alert_id} in investigation.alerts (run `make alerts`?)")
    return Alert.model_validate(row)


async def run(alert: Alert, decisions: list[str], real: frozenset[str]) -> None:
    settings = get_settings()
    graph = build_graph(
        await make_nodes(real, settings),
        max_steps=settings.max_steps_per_case,
        max_review_rounds=settings.max_review_rounds,
    )
    config = {"configurable": {"thread_id": f"cli-{uuid.uuid4().hex[:8]}"}}

    agents = ", ".join(sorted(real)) if real else "none (all fake)"
    print(f"Alert {alert.alert_id} on {alert.account_id} ({alert.reason}); real agents: {agents}")
    payload: Any = {"alert": alert, "events": [f"alert {alert.alert_id} received"]}
    for action in decisions:
        async for chunk in graph.astream(payload, config, stream_mode="updates"):
            _print_update(chunk)
        state = (await graph.aget_state(config)).values
        draft = state["draft"]
        print(f"\nDraft recommendation: {draft.recommendation} (typology: {draft.typology})")
        print(f"Ledger entries: {', '.join(entry.id for entry in state.get('ledger', []))}")
        print(f"Investigator decides: {action}\n")
        note = "Check the counterparties one more hop out." if action == "more_work" else None
        payload = Command(resume={"action": action, "note": note, "decided_by": "cli"})
    async for chunk in graph.astream(payload, config, stream_mode="updates"):
        _print_update(chunk)
    final = (await graph.aget_state(config)).values
    print(f"\nFinal status: {final['status']} after {final['steps']} steps")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="copilot")
    sub = parser.add_subparsers(dest="command", required=True)

    decision_help = "What the investigator decides. more_work loops once, then escalates."
    choices = ["escalate", "close", "more_work"]

    dry = sub.add_parser("dry-run", help="Run a sample alert with fake agents")
    dry.add_argument("--alert", help="Sample alert ID, e.g. SMP-004 (default: the first one)")
    dry.add_argument("--decision", choices=choices, default="escalate", help=decision_help)

    real_run = sub.add_parser("run", help="Run one alert from the database")
    real_run.add_argument("alert_id", help="e.g. DEV-001")
    real_run.add_argument("--decision", choices=choices, default="escalate", help=decision_help)
    real_run.add_argument("--real", help="Agents on real models (default: REAL_AGENTS)")

    args = parser.parse_args(argv)
    decisions = ["more_work", "escalate"] if args.decision == "more_work" else [args.decision]

    if args.command == "dry-run":
        alerts = {alert.alert_id: alert for alert in load_sample_alerts()}
        alert = alerts[args.alert] if args.alert else next(iter(alerts.values()))
        asyncio.run(run(alert, decisions, frozenset()))
    else:
        real = parse_agent_list(args.real) if args.real else get_settings().real_agent_set()
        asyncio.run(run(load_db_alert(args.alert_id), decisions, real))


if __name__ == "__main__":
    main()
