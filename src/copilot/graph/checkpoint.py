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

# Every one of our classes that can appear in the state. If you add a new type to
# graph/state.py, add it here too, or loading a checkpoint will refuse it.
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


# The serializer turns the state into bytes and back. It will only rebuild the types above.
def make_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=STATE_TYPES)


# Keeps checkpoints in memory: they are lost when the program stops. The API can use
# Postgres instead (CHECKPOINTER=postgres), so a paused case survives a restart.
def memory_checkpointer() -> InMemorySaver:
    """In-process checkpoints: fine for tests, dry runs and evals."""
    return InMemorySaver(serde=make_serializer())
