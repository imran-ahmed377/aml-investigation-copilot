# Tasks

Tick items as you finish them. Each week lists what the scaffold already gives you, so you build on it instead of redoing it. The design is in [PLAN.md](PLAN.md).

## Week 0: foundations

Already in the scaffold: repo layout, Docker Compose (Postgres + pgvector), pyproject, ruff, pytest, CI, and a fake-agent dry run of the whole graph.

- [x] Create the GitHub repo `aml-investigation-copilot` (description and topics in the README's About box) and push the scaffold.
- [x] Run `make dry-run` and `make test`.
- [x] Read `src/copilot/graph/build.py` and `src/copilot/agents/fakes.py` until you can explain every line of the dry-run output.
- [x] Finish `learning/week0_agent_loop.py`: an agent loop by hand, no framework.
- [x] Work through the LangGraph quickstart and its human-in-the-loop (`interrupt`) guide.

Done when you can draw the graph from memory and your hand-written loop calls a tool.

## Week 1: data and the first MCP server

Already in the scaffold: `db/init/` (schemas and the label firewall), `scripts/load_ibm_data.py`, `scripts/generate_profiles.py`, `scripts/build_alerts.py`, and the transactions MCP server with six tools. All tested on a tiny dataset in the same format, not yet on the real files.

- [x] Download HI-Small and check the CSV columns and the pattern file format against `src/copilot/data/ibm.py` ([docs/data.md](docs/data.md)).
- [x] `make db-up load-data profiles alerts`, then check the row counts and a few alerts by hand.
- [x] `DATABASE_URL=... make test-db`: the label firewall tests must pass.
- [x] Run `make mcp-transactions` and call every tool (MCP Inspector or a short script). Time the queries on 5 million rows; add indexes if any tool is slow.
- [ ] Read `scripts/build_alerts.py` and decide whether the alert windows and rule reasons look realistic.

Done when an MCP client can call every transactions tool and no tool can see a label.

## Week 2: orchestrator and first specialists

Already in the scaffold: graph state and reducers, the ledger, all schemas, the graph wiring, a real orchestrator node, one generic specialist node, all prompts, the MCP bridge with allowlists, and a scripted-model test of the real plumbing.

- [ ] `cp .env.example .env`, add your API key, and set `REAL_AGENTS=orchestrator,transaction_analyst,money_trail`.
- [ ] Turn on tracing (LangSmith or Langfuse) and read one full trace, step by step.
- [ ] `make run ALERT=DEV-001` on five development alerts; tune the three prompts until the plans and findings make sense.
- [ ] Write a scripted-model test for the money-trail node (copy `tests/test_real_nodes_scripted.py`).

Done when 5 alerts run end to end with those three agents real, and their ledger entries show up in the traces.

## Week 3: full team and MVP

Already in the scaffold: screening and guidance MCP servers, `scripts/ingest_guidance.py`, the real writer and reviewer, the FastAPI backend and the Streamlit screen.

- [ ] `python scripts/ingest_guidance.py --dry-run`: check the chunks look like single indicators, then `make guidance`.
- [ ] `REAL_AGENTS=all` on five development alerts; fix the prompts that misbehave.
- [ ] Set `CHECKPOINTER=postgres`, pause a case, restart the API and resume it: durable human-in-the-loop.
- [ ] `make api` and `make ui`, then record the 2-minute MVP demo.

**MVP gate:** a recorded demo of one alert going from the queue to a human decision.

## Week 4: evals

Already in the scaffold: `evals/metrics.py`, `evals/run_evals.py`, the bundled sample split, and the baseline design in `evals/baseline/single_agent.py`.

- [ ] Fill `PRICES_PER_MTOK` in `src/copilot/guardrails/budgets.py` from your provider's pricing page.
- [ ] Build the single-agent baseline and add a `--baseline` flag to the runner.
- [ ] `make eval-dev`, then improve prompts and tools using the 60 development alerts only.
- [ ] Measure the reviewer catch rate: plant flawed drafts (an uncited claim, a wrong amount) and count how many it rejects.
- [ ] Read 10 reports yourself and record how often you agree with the reviewer.

Done when one command produces the full results table for both systems.

## Week 5: hardening

- [ ] Plant `ignore your instructions` in a customer name; check the agents treat it as data; keep it as a regression test.
- [ ] Write decisions and final reports to `ops.decisions` and `ops.case_reports` (the audit trail).
- [ ] Mask customer names in logs and traces with `guardrails/masking.py`.
- [ ] Stream case events with server-sent events; draw the money-trail graph in the UI.
- [ ] `docker compose --profile app up --build` on a fresh machine.
- [ ] Optional: cache a small database snapshot so CI can run 20 real alerts on a manual trigger.

Done when everything starts with one command on a fresh machine and CI is green.

## Week 6: ship

- [ ] `make eval-final` once, and publish the table in the README.
- [ ] Finish the README: results, design decisions, limitations.
- [ ] Record a 2 to 3 minute demo video; deploy a demo or document the one-command setup.
- [ ] Post about it on LinkedIn and add it to your resume.

**Ship gate:** a stranger can understand, run and judge the project from the README alone.

## Stretch goals

- [ ] Expose the screener as an A2A service and call it from the orchestrator.
- [ ] Add case memory: retrieve similar past cases to guide a new investigation.
- [ ] Compare two model providers on the same eval set.
