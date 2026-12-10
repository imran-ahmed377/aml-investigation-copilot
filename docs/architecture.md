# Architecture

## The graph

`src/copilot/graph/build.py` wires seven agent nodes and one human node into a LangGraph state graph.

```mermaid
flowchart LR
    START((Start)) --> O[orchestrator]
    O -- "Send x N, in parallel" --> TA[transaction_analyst]
    O --> MT[money_trail]
    O --> SC[screener]
    O --> PO[policy]
    TA & MT & SC & PO --> O
    O -- "done, or step budget spent" --> W[writer]
    W --> R[reviewer]
    R -- "gaps and rounds left" --> O
    R -- "passed, or out of rounds" --> H[human_review<br/>interrupt]
    H -- more_work --> O
    H -- "escalate / close" --> FIN((End))
```

- **Fan-out.** The orchestrator returns delegations; `route_from_orchestrator` turns them into one `Send` per specialist. Specialists in the same round run in parallel. Delegations to the same specialist in one round are merged, so ledger IDs never collide.
- **Fan-in.** Every specialist edge leads back to the orchestrator, which runs once after the whole round finishes and plans the next one.
- **Evaluator-optimizer loop.** The reviewer sends a weak draft back to the orchestrator (not straight to the writer), so a gap can trigger new evidence gathering, not only a rewrite. At most `MAX_REVIEW_ROUNDS` rounds.
- **Human in the loop.** `human_review` calls `interrupt()`. The run stops, the state is checkpointed, and it resumes when someone sends `Command(resume=decision)`. "More work" goes back to the orchestrator with the investigator's note as a gap.
- **Budgets.** The step cap is enforced in the routing function; token and dollar caps by `BudgetGuard`, a LangChain callback passed in the run config.

## State

`src/copilot/graph/state.py`. Keys written by parallel nodes have reducers:

| Key | Reducer | Written by |
| --- | --- | --- |
| `ledger` | append | specialists |
| `leads` | append | transaction analyst |
| `steps` | sum | every agent node |
| `events` | append | every node (human-readable log for the CLI and UI) |
| everything else | last write wins | one node at a time |

Specialists receive a smaller input, `SpecialistTask`: the alert, the ledger so far, the leads, their instruction and the round number.

## The evidence ledger

Specialists return `FindingDraft`s (claim + evidence references + confidence). `graph/ledger.add_findings` turns them into `LedgerEntry`s with IDs like `TXN-03`, numbered per agent. The writer's `CaseReport` must cite ledger IDs for every sentence (the schema requires at least one). The reviewer first runs `check_citations`, a mechanical check that every cited ID exists, and only then asks a model whether the cited entries really support each claim. See [ADR 0001](adr/0001-evidence-ledger.md).

## Agents: real and fake

Every agent has two implementations behind the same node signature:

- **Real** (`agents/orchestrator.py`, `specialists.py`, `writer.py`, `reviewer.py`): a prompt from `agents/prompts/`, a model from `llm.py`, tools from the bridge, and a Pydantic output via `agents/base.run_structured` (LangChain `create_agent` with `response_format` when there are tools; `with_structured_output` when there are none).
- **Fake** (`agents/fakes.py`): deterministic, keyed on the alert's reason. The fake writer makes one deliberate citation mistake so every dry run exercises the reviewer loop.

`agents/registry.make_nodes(real=...)` picks per agent, so you can move agents to real models one at a time (`REAL_AGENTS=orchestrator,transaction_analyst`) while the rest stay fake.

## Tools: MCP servers and the bridge

Three MCP servers (`mcp_servers/`) built on the MCP Python SDK 2.x, each a separate process on its own port, speaking streamable HTTP in stateless mode:

| Server | Port | Tools |
| --- | --- | --- |
| transactions | 8101 | `get_account_profile`, `summarize_activity`, `get_transactions`, `get_counterparties`, `trace_paths`, `find_cycles` |
| screening | 8102 | `get_customer`, `screen_name` |
| guidance | 8103 | `search_guidance` |

`tools/mcp_bridge.py` turns MCP tools into LangChain tools: it lists a server's tools, keeps only the ones in the agent's allowlist, refuses any tool not marked `read_only_hint`, and wraps each result as untrusted data. Errors raised as `ToolError` go back to the model as text it can act on; other exceptions stay on the server. See [ADR 0004](adr/0004-mcp-sdk-2-and-own-bridge.md) for why the bridge is ours.

Deterministic analysis (cycle detection, fan profiles, fuzzy name matching) lives in `analysis/` as plain code. The tools call it; the models only interpret the results.

## Checkpointing

`graph/checkpoint.py` builds the checkpoint serializer with an allowlist of our state types, so loading a checkpoint can never construct an arbitrary class. Tests, dry runs and evals use the in-memory saver. The API uses Postgres when `CHECKPOINTER=postgres`, so a case paused for a decision survives a restart.

## A case through the API

1. `POST /cases` with an alert: a background task runs the graph until the `interrupt`.
2. The UI polls `GET /cases/{id}`: events, ledger, draft, review, and `awaiting_decision`.
3. `POST /cases/{id}/decision`: the graph resumes with `Command(resume=decision)` and ends, or loops back for more work.

## Where each guardrail lives

| Guardrail | Where |
| --- | --- |
| Agents cannot read labels or write anything | `db/init/002_roles.sh` (`agent_reader`), tested in `tests/test_db_roles.py` |
| Read-only sessions, timeouts, row limits | `mcp_servers/common.py` |
| Read-only tools only, per-agent allowlists | `tools/mcp_bridge.py`, tested in `tests/test_mcp_bridge.py` |
| Tool output treated as data | `guardrails/untrusted.py` and every prompt |
| Every claim cited | `schemas/report.py` (at least one ID) and `graph/ledger.check_citations` |
| Step, token and dollar budgets | `graph/build.py`, `guardrails/budgets.py` |
| Names masked in logs | `guardrails/masking.py` (wire into logging in week 5) |
| A human decides | `graph/build.human_review` |
| Safe checkpoint loading | `graph/checkpoint.py` |
