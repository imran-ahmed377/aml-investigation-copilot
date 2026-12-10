"""Checkpointing: how a paused case survives until the investigator decides.

LangGraph saves the state after every step. When it loads a checkpoint it rebuilds
Python objects, so it should only rebuild types we trust: an attacker who can write
to the checkpoint store must not be able to make us construct arbitrary classes.
We allowlist our own state types (LangGraph's safe built-ins are always allowed).
"""

from __future__ import annotations

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from copilot import schemas

STATE_TYPES = (
    schemas.Alert,
    schemas.Delegation,
    schemas.LedgerEntry,
    schemas.EvidenceRef,
    schemas.Lead,
    schemas.Typology,
    schemas.CaseReport,
    schemas.Claim,
    schemas.TimelineEvent,
    schemas.ReviewVerdict,
    schemas.Decision,
)


def make_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=STATE_TYPES)


def memory_checkpointer() -> InMemorySaver:
    """In-process checkpoints: fine for tests, dry runs and evals."""
    return InMemorySaver(serde=make_serializer())
