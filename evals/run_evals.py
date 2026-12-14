"""Run the system on labelled alerts and score it.

    python -m evals.run_evals --split sample --dry-run      # fake agents, bundled samples (CI)
    python -m evals.run_evals --split dev --real all        # 60 development alerts
    python -m evals.run_evals --split final --real all      # 150 held-out alerts, run once

Each case runs until the human-review pause; the draft's recommendation is the prediction.
Writes evals/results/runs/<time>-<split>.jsonl and evals/results/summary-<split>.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from copilot.agents.registry import make_nodes
from copilot.config import get_settings, parse_agent_list
from copilot.graph.build import build_graph
from copilot.guardrails.budgets import BudgetGuard, cost_usd, total_tokens
from copilot.samples import Truth, load_sample_cases
from copilot.schemas import Alert, Typology
from evals.metrics import CaseResult, faithfulness, summarize, to_markdown

RESULTS = Path("evals/results")

# CASES_SQL joins the alerts with their answers in the eval schema. Only the eval_reader role
# may read that schema; the agents' role (agent_reader) cannot.
CASES_SQL = """
SELECT a.alert_id, a.account_id, a.window_start, a.window_end, a.reason,
       t.is_laundering, t.typology
FROM investigation.alerts a JOIN eval.alert_truth t USING (alert_id)
WHERE t.split = %(split)s
ORDER BY a.alert_id
"""


# The "sample" split comes from the bundled file; "dev" and "final" come from the database.
def load_cases(split: str, limit: int | None) -> list[tuple[Alert, Truth]]:
    if split == "sample":
        cases = load_sample_cases()
    else:
        with psycopg.connect(get_settings().eval_database_url, row_factory=dict_row) as conn:
            rows = conn.execute(CASES_SQL, {"split": split}).fetchall()
        cases = [
            (
                Alert.model_validate(row),
                Truth(row["is_laundering"], Typology(row["typology"]) if row["typology"] else None),
            )
            for row in rows
        ]
    return cases[:limit] if limit else cases


# Run one alert and score it.
async def run_case(graph, alert: Alert, truth: Truth) -> CaseResult:
    settings = get_settings()
    # A fresh budget guard per case: it counts this case's tokens and stops the run if it
    # overspends. It is passed in "callbacks", so LangChain calls it after every model call.
    guard = BudgetGuard(settings.max_tokens_per_case, settings.max_usd_per_case)
    config = {
        "configurable": {"thread_id": f"eval-{alert.alert_id}-{uuid.uuid4().hex[:6]}"},
        "callbacks": [guard],
    }
    # ainvoke() returns when the graph pauses at human_review. Evals never resume it: the draft's
    # recommendation is the prediction we score.
    started = time.perf_counter()
    error = None
    try:
        await graph.ainvoke({"alert": alert}, config)
    except Exception as exc:  # recorded, so one failure does not stop the run
        error = f"{type(exc).__name__}: {exc}"
    # Read the paused state and build the result. Even a failed run still gives its steps, time
    # and tokens.
    values = (await graph.aget_state(config)).values
    draft = values.get("draft")
    return CaseResult(
        alert_id=alert.alert_id,
        truth_laundering=truth.is_laundering,
        truth_typology=truth.typology.value if truth.typology else None,
        recommendation=draft.recommendation if draft and not error else None,
        predicted_typology=draft.typology.value if draft and not error else None,
        faithfulness=faithfulness(draft, values.get("ledger", [])) if draft else None,
        steps=values.get("steps", 0),
        review_rounds=values.get("review_rounds", 0),
        seconds=round(time.perf_counter() - started, 2),
        tokens=total_tokens(guard.usage_metadata),
        cost_usd=cost_usd(guard.usage_metadata),
        error=error,
    )


# Build the graph once, run every case, then print and save the results.
async def main_async(args: argparse.Namespace) -> None:
    settings = get_settings()
    real = frozenset() if args.dry_run else parse_agent_list(args.real)
    graph = build_graph(
        await make_nodes(real, settings),
        max_steps=settings.max_steps_per_case,
        max_review_rounds=settings.max_review_rounds,
    )
    cases = load_cases(args.split, args.limit)
    print(f"Running {len(cases)} {args.split} cases ({'fake' if not real else sorted(real)})")
    results = []
    for alert, truth in cases:  # sequential: easier to read traces, kinder to rate limits
        result = await run_case(graph, alert, truth)
        results.append(result)
        status = result.error or f"{result.recommendation} ({result.predicted_typology})"
        print(f"  {alert.alert_id}: {status}")

    # Turn the case results into the scores and the markdown table.
    summary = summarize(results)
    table = to_markdown(summary)
    print("\n" + table)

    # Save two files: every case as one JSON line (runs/, ignored by git), and the summary table
    # (summary-<split>.md, committed).
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    runs = RESULTS / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    with (runs / f"{stamp}-{args.split}.jsonl").open("w", encoding="utf-8") as handle:
        for result in results:
            handle.write(json.dumps(asdict(result)) + "\n")
    mode = "fake agents" if not real else f"real agents: {', '.join(sorted(real))}"
    (RESULTS / f"summary-{args.split}.md").write_text(
        f"# Eval results: {args.split}\n\nRun {stamp}, {mode}.\n\n{table}\n", encoding="utf-8"
    )


# The command-line options.
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["sample", "dev", "final"], default="sample")
    parser.add_argument(
        "--real", default="all", help="Agents on real models (ignored with --dry-run)"
    )
    parser.add_argument("--dry-run", action="store_true", help="Use fake agents only")
    parser.add_argument("--limit", type=int, help="Run only the first N cases")
    asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    main()
