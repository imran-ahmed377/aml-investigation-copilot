# Evaluation

The eval suite turns the demo into evidence: it runs the whole system on labelled alerts and compares it with a single-agent baseline.

## Metrics

| Metric | How it is measured | What it tells you |
| --- | --- | --- |
| Escalation recall | Share of true laundering alerts the draft recommends escalating | Whether it misses real cases, the costly error in AML |
| Escalation precision | Share of escalations that are true laundering | Whether investigators would drown in false alarms |
| Typology accuracy | Draft typology against the pattern file, on alerts that have one | Whether the money-trail reasoning is right, not just the verdict |
| Evidence faithfulness | Share of report sentences whose cited IDs all exist in the ledger; plus your spot checks of whether entries support claims | Whether the report can be trusted |
| Reviewer catch rate | Planted flaws (an uncited claim, a wrong amount) the reviewer rejects | Whether the critic works |
| Steps and review rounds per case | From the graph state | Whether the orchestrator plans or flails |
| Seconds, tokens, dollars per case | Wall time; `BudgetGuard` token counts; `PRICES_PER_MTOK` | Whether it could run at volume |

The prediction is the draft's recommendation at the moment the run pauses for human review: the system's own call, before any person weighs in.

## Splits and protocol

- `sample`: six invented alerts bundled with the package. Fake agents only. CI runs this to keep the harness working.
- `dev`: 60 alerts. Iterate on prompts and tools here as much as you like.
- `final`: 150 held-out alerts. Never tune on them. Run once, before publishing.

```bash
make eval-sample              # fake agents, no keys
make eval-dev                 # real agents (REAL_AGENTS is ignored; --real all)
make eval-final
python -m evals.run_evals --split dev --real orchestrator,writer --limit 10
```

Each run writes `evals/results/runs/<time>-<split>.jsonl` (one line per case, ignored by git) and `evals/results/summary-<split>.md` (committed).

## The baseline

One agent, every tool, one prompt, the same model, on the same alerts (`evals/baseline/`, week 4). If the multi-agent system loses on a metric, report it and explain the trade-off: a measured trade-off is a better interview answer than an untested claim that multi-agent is better.

## Cost

Token counts come from LangChain's usage metadata. Dollar cost needs your provider's prices in `src/copilot/guardrails/budgets.py`; until then it is reported as unknown rather than guessed. Pin model versions in `.env` and keep them with each run.

## Real evals run locally

The dataset needs a Kaggle login, so CI cannot load it. CI runs the sample split with fake agents; real evals run on your machine. Week 5 has an optional task to cache a small database snapshot for a manual CI run.
