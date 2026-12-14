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


# Print what happened in one graph step. Each chunk is {node name: the update it returned}.
# The special "__interrupt__" key means the graph has paused for the human.
def _print_update(chunk: dict[str, Any]) -> None:
    for node, update in chunk.items():
        if node == "__interrupt__":
            print("  -- paused for human review --")
            continue
        for line in (update or {}).get("events", []):
            print(f"  {line}")


# Read one alert from the database, for `copilot run DEV-001`.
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


# Run one alert through the whole graph, playing the investigator with the given decisions.
async def run(alert: Alert, decisions: list[str], real: frozenset[str]) -> None:
    settings = get_settings()
    # Build the graph with the chosen agents (real or fake) and the budgets from the settings.
    graph = build_graph(
        await make_nodes(real, settings),
        max_steps=settings.max_steps_per_case,
        max_review_rounds=settings.max_review_rounds,
    )
    # The thread_id names this run. The checkpointer saves the state under it, which is how the
    # graph finds the paused run again when we resume it.
    config = {"configurable": {"thread_id": f"cli-{uuid.uuid4().hex[:8]}"}}

    agents = ", ".join(sorted(real)) if real else "none (all fake)"
    print(f"Alert {alert.alert_id} on {alert.account_id} ({alert.reason}); real agents: {agents}")
    # The first input is the starting state: just the alert.
    payload: Any = {"alert": alert, "events": [f"alert {alert.alert_id} received"]}
    # For each decision: run until the graph pauses at human_review, show the draft, then turn the
    # decision into Command(resume=...). That Command is the input of the next run, and it
    # continues the paused graph instead of starting a new one.
    for action in decisions:
        # stream_mode="updates": get each node's update as soon as it finishes, so we can print it.
        async for chunk in graph.astream(payload, config, stream_mode="updates"):
            _print_update(chunk)
        # Read the saved state of the paused run to show the draft.
        state = (await graph.aget_state(config)).values
        draft = state["draft"]
        print(f"\nDraft recommendation: {draft.recommendation} (typology: {draft.typology})")
        print(f"Ledger entries: {', '.join(entry.id for entry in state.get('ledger', []))}")
        print(f"Investigator decides: {action}\n")
        note = "Check the counterparties one more hop out." if action == "more_work" else None
        payload = Command(resume={"action": action, "note": note, "decided_by": "cli"})
    # Send the last decision and let the graph run to the end.
    async for chunk in graph.astream(payload, config, stream_mode="updates"):
        _print_update(chunk)
    final = (await graph.aget_state(config)).values
    print(f"\nFinal status: {final['status']} after {final['steps']} steps")


# The command line: two sub-commands, "dry-run" and "run", built with argparse.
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
    # "more_work" means two pauses: first send it back for more work, then escalate.
    decisions = ["more_work", "escalate"] if args.decision == "more_work" else [args.decision]

    # dry-run: a sample alert and frozenset() = no real agents (all fake).
    # run: an alert from the database, with the agents named in --real or in REAL_AGENTS.
    if args.command == "dry-run":
        alerts = {alert.alert_id: alert for alert in load_sample_alerts()}
        alert = alerts[args.alert] if args.alert else next(iter(alerts.values()))
        asyncio.run(run(alert, decisions, frozenset()))
    else:
        real = parse_agent_list(args.real) if args.real else get_settings().real_agent_set()
        asyncio.run(run(load_db_alert(args.alert_id), decisions, real))


if __name__ == "__main__":
    main()
