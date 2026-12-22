# AML investigation copilot

[![ci](https://github.com/imran-ahmed377/aml-investigation-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/imran-ahmed377/aml-investigation-copilot/actions/workflows/ci.yml)

A team of AI agents investigates a flagged transaction alert and hands a human investigator an evidence-backed case file. An **orchestrator** plans each round and delegates to specialist agents. They can reach data only through **read-only MCP tools**. Every claim in the report cites an entry in an **evidence ledger**, a **reviewer** agent rejects anything uncited, and **a person makes every decision**.

> Demo video: coming at the end of week 6 (see [TASKS.md](TASKS.md)).

## How it works

```mermaid
flowchart TD
    A[Flagged alert] --> O[Orchestrator<br/>plans, delegates, decides when to stop]
    O -->|parallel| S1[Transaction analyst]
    O -->|parallel| S2[Money-trail agent]
    O -->|parallel| S3[KYC and sanctions screener]
    O -->|parallel| S4[Policy agent]
    S1 & S2 & S3 & S4 -->|findings| L[(Evidence ledger)]
    L --> O
    O -->|enough evidence| W[Case writer<br/>cites ledger IDs only]
    W --> R{Reviewer}
    R -->|gaps, max 2 rounds| O
    R -->|passed| H[/Human investigator/]
    H -->|more work| O
    H -->|escalate or close| D[Decision and audit trail]

    subgraph MCP[Read-only MCP servers]
        T1[transactions]
        T2[screening]
        T3[guidance RAG]
    end
    S1 -.-> T1
    S2 -.-> T1
    S3 -.-> T2
    S4 -.-> T3
```

| Agent | Job | Tools |
| --- | --- | --- |
| Orchestrator | Plans each round, delegates, decides when the evidence is enough | none: it only delegates |
| Transaction analyst | Profiles the account's activity in the alert window | `get_account_profile`, `get_transactions`, `summarize_activity` |
| Money-trail agent | Follows funds up to 3 hops and names the pattern (fan-in, fan-out, cycle...) | `get_counterparties`, `trace_paths`, `find_cycles` |
| KYC and sanctions screener | Compares activity with the profile; fuzzy-matches names against a watchlist | `get_customer`, `screen_name` |
| Policy agent | Matches findings to FINTRAC money laundering indicators | `search_guidance` (pgvector) |
| Case writer | Drafts the report from ledger entries only | none |
| Reviewer | Checks citations mechanically, then checks support with a model | none |

## What this project demonstrates

- **Orchestrator-worker multi-agent design** in LangGraph: parallel fan-out with `Send`, typed state with reducers, and an evaluator-optimizer loop (writer and reviewer).
- **Model Context Protocol** servers on the MCP Python SDK 2.x (spec 2026-07-28), with a per-agent tool allowlist and a refusal of any tool not marked read-only.
- **An evidence ledger** that makes hallucination measurable: reports may cite only ledger IDs.
- **Human-in-the-loop** with `interrupt()` / `Command(resume=...)` and Postgres checkpoints, so a paused case survives a restart.
- **A label firewall**: ground truth lives in a schema the agents' database role cannot read, and a test proves it.
- **Evaluation**: recall, precision, typology accuracy, faithfulness, cost and latency per case, against a single-agent baseline.
- **Engineering hygiene**: typed outputs (Pydantic), guardrails, tracing, CI, Docker Compose.

## Quickstart: no API key, no database

```bash
git clone https://github.com/imran-ahmed377/aml-investigation-copilot
cd aml-investigation-copilot
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,data]"
make dry-run   # one alert end to end with deterministic fake agents
make test
```

The dry run shows the whole orchestration:

```text
Alert SMP-001 on 011-8000A1B2C (fan_out_burst); real agents: none (all fake)
  orchestrator (round 1): Start with the account's activity and the customer profile. -> transaction_analyst, screener
  screener: 2 finding(s) SCR-01, SCR-02
  transaction_analyst: 2 finding(s) TXN-01, TXN-02
  orchestrator (round 2): Follow the money and check the findings against FINTRAC indicators. -> money_trail, policy
  money_trail: 1 finding(s) TRL-01
  policy: 1 finding(s) POL-01
  orchestrator (round 3): The ledger supports a recommendation. -> writer
  writer: draft recommends escalate
  reviewer (round 1): sent back, unknown IDs ['TXN-99']
  orchestrator (round 4): Close the open gaps before the next draft. -> transaction_analyst
  transaction_analyst: 1 finding(s) TXN-03
  orchestrator (round 5): The ledger supports a recommendation. -> writer
  writer: draft recommends escalate
  reviewer (round 2): passed
  -- paused for human review --
```

## Full setup

1. `cp .env.example .env` and add your model API key.
2. `make setup && make db-up` (Postgres with pgvector in Docker; schemas and roles are created on first start).
3. Download the HI-Small files ([docs/data.md](docs/data.md)), then `make load-data profiles alerts guidance`.
4. Start the MCP servers (`make mcp-transactions`, `make mcp-screening`, `make mcp-guidance`), the API (`make api`) and the UI (`make ui`), or everything at once with `make up`.
5. Switch agents to real models one at a time with `REAL_AGENTS` in `.env`, e.g. `REAL_AGENTS=orchestrator,transaction_analyst`, then `make run ALERT=DEV-001`.

## Results

To be filled in after the final evaluation (week 6). See [docs/evaluation.md](docs/evaluation.md) for how each number is measured.

| Metric | Multi-agent | Single-agent baseline |
| --- | --- | --- |
| Escalation recall | | |
| Escalation precision | | |
| Typology accuracy | | |
| Evidence faithfulness | | |
| Cost per case (USD) | | |
| Seconds per case | | |

## Repository layout

```text
src/copilot/
  graph/          state, evidence ledger, wiring, checkpoint serializer
  agents/         orchestrator, specialists, writer, reviewer, prompts/, fakes
  mcp_servers/    transactions, screening, guidance (read-only)
  tools/          MCP-to-LangChain bridge with per-agent allowlists
  guardrails/     untrusted-data wrapping, name masking, budgets
  analysis/       graph patterns and name matching (pure code, no model)
  data/           parsers and generators used by scripts/
  api/            FastAPI backend          cli.py   dry runs and single alerts
scripts/          load data, generate profiles, build alerts, ingest guidance
evals/            metrics, runner, single-agent baseline
db/init/          schemas and roles (the label firewall)
docs/             architecture, data, evaluation, decision records
learning/         week 0 exercise: an agent loop by hand
```

## Design decisions

- [0001: The evidence ledger](docs/adr/0001-evidence-ledger.md)
- [0002: Read-only tools, enforced three times](docs/adr/0002-read-only-tools.md)
- [0003: A human makes every decision](docs/adr/0003-human-approval.md)
- [0004: MCP SDK 2.x and our own bridge](docs/adr/0004-mcp-sdk-2-and-own-bridge.md)
- [0005: OpenAI models by default](docs/adr/0005-openai-models.md)
- [0006: No label leaks through dates or alert windows](docs/adr/0006-no-leaks-through-dates.md)

## Status

The scaffold runs end to end with fake agents: graph, ledger, MCP servers, bridge, API, UI and the eval harness are in place and tested. Real-model agents, evaluation results and the demo are in progress; see [TASKS.md](TASKS.md) and [PLAN.md](PLAN.md).

## Limitations

Synthetic data only. This is a learning and portfolio project, not a compliance product, and nothing here is legal or regulatory advice. Results on synthetic data do not transfer to real transaction monitoring.

## Data and credits

- [IBM Transactions for Anti-Money Laundering](https://github.com/IBM/AML-Data), from Altman et al., [Realistic Synthetic Financial Transactions for Anti-Money Laundering Models](https://arxiv.org/abs/2306.16424). Check the dataset page for its license.
- [FINTRAC guidance](https://fintrac-canafe.canada.ca/guidance-directives/guidance-directives-eng): money laundering and terrorist financing indicators for financial entities.
- [Consolidated Canadian Autonomous Sanctions List](https://www.international.gc.ca/world-monde/international_relations-relations_internationales/sanctions/consolidated-consolide.aspx?lang=eng) (Global Affairs Canada), as the shape of the synthetic watchlist.

## License

[MIT](LICENSE)
