"""TODO(week 4): the single-agent baseline.

One agent, every tool, one prompt, same model. Run it on the same alerts as the
multi-agent system and put both columns in the results table. If the multi-agent
version loses on a metric, report it and explain the trade-off.

Suggested design, so the eval harness can score it unchanged:

1. Load all tools for all specialists with copilot.tools.mcp_bridge.load_tools.
2. Ask one agent (copilot.agents.base.run_structured) for a `BaselineOutput`:
   findings (list[FindingDraft]) and a report (CaseReport) whose claims cite
   "TXN-01", "TXN-02", ... in the order the findings are listed.
3. Turn the findings into ledger entries with copilot.graph.ledger.add_findings
   (agent "transaction_analyst" gives exactly those IDs).
4. Wrap it in a one-node LangGraph graph whose state has `draft` and `ledger`, so
   evals/run_evals.py can run and score it like the main graph.
5. Add a `--baseline` flag to evals/run_evals.py and a second column to the table
   (evals.metrics.to_markdown already accepts a baseline summary).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from copilot.schemas import CaseReport, FindingDraft


# What the single agent must return: its findings and a report, in one object.
class BaselineOutput(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list)
    report: CaseReport


# Not written yet: this is a Week 4 task (see TASKS.md and the plan in the docstring above).
def build_baseline_graph(*args, **kwargs):
    raise NotImplementedError("Week 4: build the single-agent baseline (see the module docstring)")
