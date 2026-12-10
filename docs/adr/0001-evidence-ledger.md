# 0001: The evidence ledger

Status: accepted
Date: 2026-12-09

## Context

A model writing a case report can state things the investigation never found. In AML that is worse than useless: an investigator might escalate, or close, on an invented fact. We need hallucination to be both prevented and measurable.

## Decision

All evidence flows through one ledger in the graph state.

- Specialists return `FindingDraft`s: a claim, at least one evidence reference (transaction ID, profile, watchlist entry, guidance URL) and a confidence.
- `graph/ledger.add_findings` assigns IDs per agent (`TXN-01`, `TRL-02`, `SCR-01`, `POL-03`). Parallel agents never collide because each numbers only its own prefix.
- The `CaseReport` schema requires every sentence to cite at least one ledger ID.
- The reviewer runs a mechanical citation check before any model call, then a model judges whether the cited entries support each claim.

## Consequences

- Faithfulness becomes a number (share of sentences with valid citations), not a feeling.
- The reviewer's first check is free and deterministic.
- Every claim in the UI links back to the data behind it, which is what an investigator needs.
- The writer is more constrained and reports read more mechanically. That is the right trade for this domain.
