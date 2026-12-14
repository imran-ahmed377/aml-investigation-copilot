import asyncio

from copilot.agents.fakes import fake_nodes
from copilot.graph.build import build_graph
from copilot.samples import load_sample_cases
from evals.metrics import CaseResult, summarize, to_markdown
from evals.run_evals import run_case


# A helper that builds a CaseResult, filling the fields these tests do not care about.
def result(alert_id, truth, recommendation, truth_typ=None, pred_typ=None):
    return CaseResult(
        alert_id=alert_id,
        truth_laundering=truth,
        truth_typology=truth_typ,
        recommendation=recommendation,
        predicted_typology=pred_typ,
        faithfulness=1.0,
        steps=10,
        review_rounds=1,
        seconds=1.0,
        tokens=0,
        cost_usd=None,
    )


# One case of each kind (tp, fn, fp, tn), so recall and precision are both 1 / 2.
# Only the two laundering cases count for typology accuracy: one right, one wrong.
def test_summary_counts_and_ratios():
    summary = summarize(
        [
            result("a", True, "escalate", "fan_out", "fan_out"),
            result("b", True, "close", "cycle", "none"),
            result("c", False, "escalate"),
            result("d", False, "close"),
        ]
    )
    assert (summary["tp"], summary["fp"], summary["fn"], summary["tn"]) == (1, 1, 1, 1)
    assert summary["recall"] == 0.5
    assert summary["precision"] == 0.5
    assert summary["typology_accuracy"] == 0.5
    assert summary["mean_cost_usd"] is None


# With a baseline, the table gets a second column of numbers.
def test_markdown_table_has_a_baseline_column_when_given():
    summary = summarize([result("a", True, "escalate")])
    table = to_markdown(summary, baseline=summary)
    assert "Single-agent baseline" in table
    assert "| Escalation recall | 100% | 100% |" in table


# Run the real eval code (run_case) on the six bundled samples with fake agents. This is also
# what CI checks with `make eval-sample`.
def test_sample_split_end_to_end_with_fakes():
    graph = build_graph(fake_nodes())
    results = [asyncio.run(run_case(graph, alert, truth)) for alert, truth in load_sample_cases()]
    summary = summarize(results)
    assert summary["errors"] == 0
    assert summary["recall"] == 1.0
    assert summary["precision"] == 0.75, "SMP-006 is a hard negative the fakes escalate"
    assert summary["faithfulness"] == 1.0
