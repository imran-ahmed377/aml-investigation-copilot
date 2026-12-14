"""Model factory. Any provider LangChain's init_chat_model supports works here."""

from __future__ import annotations

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from copilot.config import Settings


# temperature=0 makes the models as repeatable as possible, which matters for evals.
# Two model roles: a strong one for thinking work, a cheap one for many small tool calls.
def orchestrator_model(settings: Settings) -> BaseChatModel:
    """The stronger model: plans, writes and reviews."""
    return init_chat_model(settings.orchestrator_model, temperature=0)


def specialist_model(settings: Settings) -> BaseChatModel:
    """The cheaper, faster model: does the evidence gathering."""
    return init_chat_model(settings.specialist_model, temperature=0)
