# 0003: A human makes every decision

Status: accepted
Date: 2026-12-09

## Context

Escalating a customer, or closing an alert, has consequences for real people and regulatory duties for the institution. Banks deploying agents keep a person accountable for the outcome.

## Decision

The graph ends every investigation at `human_review`, which calls LangGraph's `interrupt()`. The run is checkpointed and waits. The investigator escalates, closes, or sends the case back with a note, which becomes a gap for the orchestrator. Only tests, evals and CLI dry runs resume automatically.

## Consequences

- The system recommends; it never decides. This is also how the evals are defined: the prediction is the draft at the pause.
- Paused cases must survive restarts, hence Postgres checkpoints in the API and an allowlisted checkpoint serializer.
- The decision and its note are part of the audit trail (written to `ops.decisions` from week 5).
