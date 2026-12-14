# CLAUDE.md

Context for Claude Code in this repository.

## The project

A multi-agent AML investigation copilot. An orchestrator delegates to four evidence specialists (transaction analyst, money-trail, screener, policy) that reach data only through read-only MCP tools. Findings go into an evidence ledger; a writer drafts a report citing ledger IDs only; a reviewer checks it; a human decides. Read [PLAN.md](PLAN.md) for the design, [TASKS.md](TASKS.md) for what is next and [docs/architecture.md](docs/architecture.md) for how the parts fit.

## The owner is learning

This is a portfolio project and a way to learn agentic AI. When you implement something:

- Say in a few sentences why the design is the way it is, before or after the change.
- Work in small, reviewable steps, one concern per change.
- Do not finish `learning/week0_agent_loop.py` unless asked: the owner writes it by hand.
- Tick the matching item in TASKS.md when a task is done.

## Code comments

The owner learns from reading the code, so every piece of code you write or change gets explanatory comments, without being asked. Match the style already in the repo:

- Comment each chunk, not each line: every function and class, and each step inside a longer function. Put the comment on the line above the chunk, at the same indentation.
- Say what the chunk does and why, in simple English: short sentences, plain words, and a short explanation of a technical term the first time it appears.
- Do not repeat what the code already says (`# add 1 to i`). Explain the purpose, the reason, or the catch.
- When you change code, update its comments in the same change. A wrong comment is worse than none.
- Lines stay within 100 characters: ruff checks comments too.
- This covers tests (what each test proves), scripts, SQL (`--`), shell, YAML, the Makefile and the Dockerfile, not only `src/`.
- Never add comments to `src/copilot/agents/prompts/*.md` or anything else a model reads: the comment would become part of the prompt and change the model's behaviour.

## Commands

```bash
make setup          # install with every extra
make dry-run        # one sample alert, fake agents, no keys, no database
make run ALERT=DEV-001   # one database alert with REAL_AGENTS
make test           # unit tests; database tests skip without DATABASE_URL
make test-db        # label firewall tests against the local Postgres
make lint           # ruff check + format check
make format         # ruff fix + format
make eval-sample    # eval harness on the sample split, fake agents (what CI runs)
make db-up          # Postgres + pgvector in Docker
make mcp-transactions | mcp-screening | mcp-guidance | api | ui | up
```

## Rules that must always hold

1. **Labels never reach agents.** Ground truth lives in the `eval` schema, readable only by `eval_reader`. MCP servers connect as `agent_reader`. Never add a tool, query, prompt or log that exposes `eval.*`. `tests/test_db_roles.py` must pass.
2. **Tools are read-only.** Every MCP tool uses `annotations=READ_ONLY`, parameterized SQL, a row limit and the read-only pool in `mcp_servers/common.py`. No tool accepts raw SQL. `tests/test_mcp_servers_read_only.py` must pass.
3. **Every finding goes through the ledger** (`graph/ledger.add_findings`). Reports cite ledger IDs only.
4. **Agents return Pydantic objects**, never free text.
5. **A human decides.** Only tests, evals and CLI dry runs may resume the `human_review` interrupt automatically.
6. **Tool output is untrusted.** It is wrapped by `guardrails/untrusted.wrap_untrusted`; prompts say to treat `<data>` as data.
7. **Errors the agent can act on are `ToolError`s.** MCP SDK 2.x hides the text of any other exception from the client.
8. **Budgets hold**: the step cap in `graph/build.py`, tokens and dollars in `guardrails/budgets.BudgetGuard`.
9. **The fake-agent path stays green**: `make dry-run` and `tests/test_graph_dry_run.py`.

## Conventions

- Python 3.12+, type hints everywhere, ruff with line length 100, pytest.
- Async for anything that does I/O.
- Settings only through `copilot.config.get_settings()`; new settings go in `.env.example` too.
- New state keys go in `graph/state.py`, with a reducer (`Annotated[..., add]`) if parallel nodes write them. New state types go in `graph/checkpoint.STATE_TYPES`.
- Prompts live in `src/copilot/agents/prompts/<agent>.md`.
- Deterministic work (maths, graph patterns, name matching) is plain code in `analysis/`, not a model call.
- A significant design decision gets a short record in `docs/adr/`.
- Never commit `.env` or anything under `data/`.

## Library notes (checked December 2026)

- **MCP Python SDK 2.x**: `FastMCP` is now `MCPServer` (`from mcp.server.mcpserver import MCPServer`). Model fields are snake_case: `input_schema`, `structured_content`, `is_error`, `read_only_hint`. `mcp.Client(server)` accepts a URL or an in-memory server object (used in tests).
- **langchain-mcp-adapters** 0.3.2 still requires `mcp<2`, so the project uses its own bridge in `tools/mcp_bridge.py` ([ADR 0004](docs/adr/0004-mcp-sdk-2-and-own-bridge.md)).
- **LangGraph 1.3**: `interrupt()` and `Command(resume=...)` for human review, `Send` for parallel fan-out, `add_node(..., input_schema=...)`. The checkpoint serializer allowlists our types (`graph/checkpoint.py`).
- **LangChain 1.5**: `create_agent(model, tools, system_prompt=..., response_format=Schema)`; the result's `structured_response` is the typed output.

## Map

```text
src/copilot/graph/        state.py, ledger.py, build.py, checkpoint.py
src/copilot/agents/       base.py, orchestrator.py, specialists.py, writer.py, reviewer.py,
                          registry.py (real vs fake per agent), fakes.py, prompts/
src/copilot/mcp_servers/  common.py, transactions_server.py, screening_server.py, guidance_server.py
src/copilot/tools/        mcp_bridge.py (allowlists, read-only check, untrusted wrapping)
src/copilot/guardrails/   untrusted.py, masking.py, budgets.py
src/copilot/analysis/     graph_patterns.py, name_matching.py
src/copilot/data/         ibm.py, synthetic.py, guidance.py, alerts.py, vectors.py
src/copilot/api/main.py   FastAPI; ui/streamlit_app.py
evals/                    metrics.py, run_evals.py, baseline/
db/init/                  001_schemas.sql, 002_roles.sh
```
