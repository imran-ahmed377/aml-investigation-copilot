# Evals

```bash
make eval-sample   # bundled sample alerts, fake agents: checks the harness (CI runs this)
make eval-dev      # 60 development alerts, real agents
make eval-final    # 150 held-out alerts: run once, before publishing
```

- `metrics.py`: pure scoring functions and the markdown table.
- `run_evals.py`: runs each alert to the human-review pause and scores the draft.
- `baseline/`: the single-agent baseline (week 4).
- `results/`: `summary-<split>.md` is committed; `runs/` holds raw per-case results and is ignored by git.

Definitions and protocol: [docs/evaluation.md](../docs/evaluation.md).
