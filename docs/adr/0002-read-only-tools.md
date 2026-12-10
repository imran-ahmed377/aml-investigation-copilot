# 0002: Read-only tools, enforced three times

Status: accepted
Date: 2026-12-09

## Context

Agents choose their own tool calls, and their inputs include untrusted text (names, memo fields). A single prompt-injected or buggy call must not be able to change data or read the evaluation labels.

## Decision

Three independent layers:

1. **Database role.** MCP servers connect as `agent_reader`: SELECT on the `investigation` schema only, no access to `eval` or `ops`, read-only by default, 5-second statement timeout (`db/init/002_roles.sh`).
2. **Session settings.** The servers' connection pool sets `default_transaction_read_only` and `statement_timeout` again on every connection (`mcp_servers/common.py`).
3. **Tool contract.** Every tool is annotated `read_only_hint=True`, takes typed parameters, runs parameterized SQL with a row limit, and none accepts raw SQL. The bridge refuses any tool without the read-only annotation and gives each agent only its allowlisted tools (`tools/mcp_bridge.py`).

## Consequences

- No single mistake opens a write path or a label leak; tests cover layers 1 and 3.
- Agents cannot run ad-hoc queries. When a question needs new data, we add a reviewed tool, which also keeps tool descriptions short and clear for the model.
