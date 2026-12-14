"""Eval metrics. Pure functions: easy to test, easy to explain in an interview."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import mean
from typing import Any

from copilot.graph.ledger import index
from copilot.schemas import CaseReport, LedgerEntry


# Everything we record about one eval case: the right answer ("truth_..."), what the system
# said, and what it cost (steps, time, tokens, dollars). A field is None when it is unknown.
@dataclass(frozen=True)
class CaseResult:
    alert_id: str
    truth_laundering: bool
    truth_typology: str | None
    recommendation: str | None  # None when the run failed
    predicted_typology: str | None
    faithfulness: float | None
    steps: int
    review_rounds: int
    seconds: float
    tokens: int
    cost_usd: float | None
    error: str | None = None

    # The system "says laundering" when its draft recommends escalation.
    @property
    def escalated(self) -> bool:
        return self.recommendation == "escalate"


def faithfulness(report: CaseReport, ledger: Sequence[LedgerEntry]) -> float:
    """Share of the report's sentences whose cited IDs all exist in the ledger (mechanical part).
    The model-judged part, whether the entries really support the claim, comes from the reviewer
    and your spot checks."""
    # Count the sentences whose citations ALL exist, then divide by the number of sentences.
    # True counts as 1 and False as 0, so sum() counts the good sentences.
    known = index(ledger)
    items = report.cited_items()
    if not items:
        return 0.0
    return sum(all(i in known for i in ids) for _, ids in items) / len(items)


# A safe division: None instead of a ZeroDivisionError when there is nothing to divide by.
def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def summarize(results: Sequence[CaseResult]) -> dict[str, Any]:
    # Failed runs are counted as errors, and left out of the scores below.
    ok = [r for r in results if r.error is None]
    # The confusion matrix:
    # tp (true positive)  = escalated, and it really was laundering
    # fp (false positive) = escalated, but it was not laundering
    # fn (false negative) = closed, but it WAS laundering (the worst mistake in AML)
    # tn (true negative)  = closed, and it was not laundering
    tp = sum(r.escalated and r.truth_laundering for r in ok)
    fp = sum(r.escalated and not r.truth_laundering for r in ok)
    fn = sum(not r.escalated and r.truth_laundering for r in ok)
    tn = sum(not r.escalated and not r.truth_laundering for r in ok)
    # Typology accuracy only makes sense for laundering cases that have a known pattern.
    typed = [r for r in ok if r.truth_laundering and r.truth_typology]
    costs = [r.cost_usd for r in ok if r.cost_usd is not None]
    faith = [r.faithfulness for r in ok if r.faithfulness is not None]
    return {
        "cases": len(results),
        "errors": len(results) - len(ok),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        # recall: of all the laundering cases, how many did we escalate?
        # precision: of all the cases we escalated, how many were really laundering?
        "recall": _ratio(tp, tp + fn),
        "precision": _ratio(tp, tp + fp),
        "typology_accuracy": _ratio(
            sum(r.predicted_typology == r.truth_typology for r in typed), len(typed)
        ),
        "faithfulness": mean(faith) if faith else None,
        "mean_steps": mean(r.steps for r in ok) if ok else None,
        "mean_review_rounds": mean(r.review_rounds for r in ok) if ok else None,
        "mean_seconds": mean(r.seconds for r in ok) if ok else None,
        "mean_tokens": mean(r.tokens for r in ok) if ok else None,
        # Report the mean cost only if EVERY case has a cost; a mean of some cases would mislead.
        "mean_cost_usd": mean(costs) if len(costs) == len(ok) and ok else None,
    }


# The rows of the results table: (label, key in the summary, number format).
ROWS = [
    ("Escalation recall", "recall", "{:.0%}"),
    ("Escalation precision", "precision", "{:.0%}"),
    ("Typology accuracy", "typology_accuracy", "{:.0%}"),
    ("Evidence faithfulness (citations)", "faithfulness", "{:.0%}"),
    ("Steps per case", "mean_steps", "{:.1f}"),
    ("Review rounds per case", "mean_review_rounds", "{:.1f}"),
    ("Seconds per case", "mean_seconds", "{:.1f}"),
    ("Tokens per case", "mean_tokens", "{:,.0f}"),
    ("Cost per case (USD)", "mean_cost_usd", "${:.3f}"),
]


# Format a number, or show "n/a" when it is missing.
def _fmt(value: Any, pattern: str) -> str:
    return "n/a" if value is None else pattern.format(value)


# Build the results table as markdown, with a second column for the baseline when given.
def to_markdown(summary: dict[str, Any], baseline: dict[str, Any] | None = None) -> str:
    header = "| Metric | Multi-agent |" + (" Single-agent baseline |" if baseline else "")
    rule = "| --- | --- |" + (" --- |" if baseline else "")
    lines = [header, rule]
    for label, key, pattern in ROWS:
        row = f"| {label} | {_fmt(summary.get(key), pattern)} |"
        if baseline:
            row += f" {_fmt(baseline.get(key), pattern)} |"
        lines.append(row)
    counts = summary
    lines.append("")
    lines.append(
        f"{counts['cases']} cases, {counts['errors']} errors. "
        f"TP {counts['tp']}, FP {counts['fp']}, FN {counts['fn']}, TN {counts['tn']}."
    )
    return "\n".join(lines)
