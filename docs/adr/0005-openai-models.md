# 0005: OpenAI models by default

Status: accepted
Date: 2026-12-15

## Context

The scaffold used Anthropic models by default (Claude Sonnet and Haiku, through `langchain-anthropic`). The owner has an OpenAI API key, not an Anthropic one, and week 2 is where real agents start to run.

The agents never import a provider's SDK. `llm.py` builds every model with `init_chat_model("<provider>:<model>")`, so the provider is a setting, not code.

## Decision

Use OpenAI by default, through `langchain-openai` (the `openai` extra, part of `all`):

- `openai:gpt-5.5` for the orchestrator, writer and reviewer, which plan, write and judge;
- `openai:gpt-5.4-mini` for the four specialists, which make most of the calls.

Both come from the models that the installed OpenAI SDK (3.69) does not list as deprecated. The first choice, `gpt-5-mini`, was shut down on 2026-12-11. The `anthropic` extra stays, outside `all`, for the stretch goal of comparing two providers.

Checked on 2026-12-15, before switching:

- both models answer through `llm.py`, with `temperature=0`;
- the real orchestrator, writer and reviewer ran a sample alert end to end with no errors, so their structured outputs (`OrchestratorStep`, `CaseReport`, the reviewer's judgement) work;
- a real transaction analyst called a tool through the MCP bridge and returned a valid `TransactionAnalysis`.

## Consequences

- Changing provider again is a package, a key and two settings (`ORCHESTRATOR_MODEL`, `SPECIALIST_MODEL`), with no code change.
- OpenAI reports dated model names, such as `gpt-5.5-2026-04-23` and `gpt-5.4-mini-2026-03-17`. `PRICES_PER_MTOK` in `guardrails/budgets.py` is keyed by the reported name, so use these names when filling it in week 4. Pin the dated names in `.env` for eval runs, so every run uses the same model.
- OpenAI retires models on a schedule. Before a long eval run, check that the pinned models are not on the deprecation list.
- Each provider turns our Pydantic schemas into its own structured-output format. After changing a schema in `schemas/`, run one real case, not only the fake-agent tests.
