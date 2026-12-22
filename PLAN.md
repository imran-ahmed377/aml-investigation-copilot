# Plan

A multi-agent copilot that investigates a flagged transaction alert and hands a human investigator an evidence-backed case file. Checklists live in [TASKS.md](TASKS.md); the design in detail is in [docs/architecture.md](docs/architecture.md).

## Goal and scope

One orchestrator plans the work and delegates to four evidence specialists; a case writer drafts the report and a reviewer checks it. Every claim in the final report points to a specific transaction or document.

It does:

- take an alert on an account and decide which leads to follow;
- pull the account's transactions, follow the money trail, screen names and match findings to FINTRAC red-flag indicators;
- draft a case narrative, have a reviewer agent check it, then pause for a person to escalate, close or ask for more work.

It deliberately does not:

- make the final call: a person always decides; the system recommends;
- touch real customer data: everything runs on public synthetic data and public guidance;
- file anything with a regulator: escalation ends at a draft report.

Done means a public repo, a short demo video and an eval results table with numbers you can quote: accuracy, cost and time per case, against a single-agent baseline.

## Agents

| Agent | Job | Tools (via MCP) | Returns |
| --- | --- | --- | --- |
| Orchestrator | Reads the alert, plans a round, delegates, decides when the evidence is enough, respects the step budget | none | `OrchestratorStep` |
| Transaction analyst | Profiles the account's activity in the alert window | `get_account_profile`, `get_transactions`, `summarize_activity` | `TransactionAnalysis` (findings, leads) |
| Money-trail agent | Follows funds up to 3 hops and names the shape | `get_counterparties`, `trace_paths`, `find_cycles` | `TrailAnalysis` (findings, typology) |
| KYC and sanctions screener | Compares activity with the profile; screens names | `get_customer`, `screen_name` | `ScreeningResult` |
| Policy agent | Finds FINTRAC indicators that fit the findings | `search_guidance` | `PolicyMatches` |
| Case writer | Drafts the narrative from ledger entries only | none | `CaseReport` |
| Reviewer | Mechanical citation check, then a model check of support; two rounds at most | none | `ReviewVerdict` |

A human investigator closes the loop: escalate, close, or send the case back with a question. The run pauses until they answer, and the decision is logged.

**The evidence ledger is the core design rule.** Every finding goes into a shared ledger in the graph state, with an ID, the claim, its evidence and the agent that made it. The writer may only cite ledger IDs, so the reviewer's check is mechanical and faithfulness can be measured. See [ADR 0001](docs/adr/0001-evidence-ledger.md).

## Data

| Source | Use |
| --- | --- |
| IBM Transactions for Anti-Money Laundering, HI-Small | About 5 million synthetic transactions, about 515,000 accounts, roughly 1 in 1,000 laundering; pattern files name the typology of many laundering attempts |
| Synthetic customer profiles (Faker) | KYC context, with planted mismatches between declared and real activity |
| Synthetic watchlist | Shaped like the Consolidated Canadian Autonomous Sanctions List, with planted near-miss names |
| FINTRAC guidance | Indicators for financial entities and STR guidance, one indicator per chunk |

The alert queue: positives are laundering attempts (centred on the most plausible account); hard negatives are clean accounts that the same monitoring rule flags for the same reason, in the same time window. 60 development alerts, 150 held-out final alerts. Labels live in a schema the agents cannot read. Details: [docs/data.md](docs/data.md).

## Stack

Python 3.12+, LangGraph 1.3, LangChain 1.5 (`create_agent`), MCP Python SDK 2.x, Pydantic 2, PostgreSQL + pgvector, NetworkX, RapidFuzz, fastembed, FastAPI, Streamlit, LangSmith or Langfuse, pytest, ruff, GitHub Actions, Docker Compose. OpenAI models by default ([ADR 0005](docs/adr/0005-openai-models.md)): a stronger model (`gpt-5.5`) plans, writes and reviews; a cheaper one (`gpt-5.4-mini`) does the specialist work.

## Guardrails

- Read-only data access, enforced three times: database role, session settings, tool annotations checked by the bridge ([ADR 0002](docs/adr/0002-read-only-tools.md)).
- Per-agent tool allowlists. No tool accepts raw SQL. Row limits and timeouts on every query.
- Budgets: steps per case (graph), tokens and dollars per case (`BudgetGuard`).
- Tool output wrapped as untrusted data; a planted prompt-injection test.
- Names masked in logs and traces.
- A human approves every outcome ([ADR 0003](docs/adr/0003-human-approval.md)).

## Evaluation

Escalation recall and precision, typology accuracy, evidence faithfulness, reviewer catch rate, steps, seconds, tokens and cost per case, all against a single-agent baseline on the same alerts. Development alerts for iteration; the final set runs once. Details: [docs/evaluation.md](docs/evaluation.md).

## Timeline

About 15 to 20 hours a week.

| Week | Focus | Gate |
| --- | --- | --- |
| 0 | Foundations: agent loop by hand, LangGraph basics, scaffold running | |
| 1 | Data loaded with labels hidden, transactions MCP server, alert queue | |
| 2 | Real orchestrator, transaction analyst and money-trail agent, tracing | |
| 3 | Full team: screener, policy, writer, reviewer, human approval, first UI | MVP: recorded demo of one alert from queue to decision |
| 4 | Evals, single-agent baseline, iteration on development alerts | |
| 5 | Hardening: guardrails, audit trail, streaming, CI, fresh-machine setup | |
| 6 | Final eval, README, demo video, deployment or one-command setup | Ship: a stranger can understand, run and judge it from the README |

Stretch: expose the screener as an A2A service; case memory (similar past cases); compare two model providers.
