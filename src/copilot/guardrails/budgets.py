"""Token and cost budgets per case.

The step budget is enforced inside the graph (see graph/build.py). Tokens are
counted by a LangChain callback that stops the run when the budget is spent.
"""

from __future__ import annotations

from typing import Any

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.outputs import LLMResult

# USD per million tokens, (input, output), keyed by the model name your provider reports.
# Left empty on purpose: fill it from your provider's pricing page. Without a price,
# cost is reported as unknown rather than guessed.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {}


# Raised when a case uses too many tokens or too much money. It stops the run.
class BudgetExceededError(RuntimeError):
    pass


# Add up the tokens of every model used in the run.
def total_tokens(usage_by_model: dict[str, Any]) -> int:
    return sum(int(usage.get("total_tokens", 0)) for usage in usage_by_model.values())


# price per million tokens * tokens / 1,000,000, for input and output separately.
def cost_usd(usage_by_model: dict[str, Any]) -> float | None:
    """Cost of a run, or None if any model used has no price in PRICES_PER_MTOK."""
    total = 0.0
    for model, usage in usage_by_model.items():
        if model not in PRICES_PER_MTOK:
            return None
        price_in, price_out = PRICES_PER_MTOK[model]
        total += int(usage.get("input_tokens", 0)) / 1e6 * price_in
        total += int(usage.get("output_tokens", 0)) / 1e6 * price_out
    return total


class BudgetGuard(UsageMetadataCallbackHandler):
    """Counts tokens across every model call in a run and stops it past the limit.

    Pass it in the run config: graph.ainvoke(state, {"callbacks": [guard], ...}).
    """

    raise_error = True  # let BudgetExceededError stop the run instead of being swallowed

    def __init__(self, max_tokens: int, max_usd: float | None = None) -> None:
        super().__init__()
        self.max_tokens = max_tokens
        self.max_usd = max_usd

    # LangChain calls this after every model call. The parent class adds the new usage to
    # self.usage_metadata; then we check both limits.
    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        super().on_llm_end(response, **kwargs)
        used = total_tokens(self.usage_metadata)
        if used > self.max_tokens:
            raise BudgetExceededError(f"Token budget spent: {used} > {self.max_tokens}")
        spent = cost_usd(self.usage_metadata)
        if self.max_usd is not None and spent is not None and spent > self.max_usd:
            raise BudgetExceededError(f"Cost budget spent: ${spent:.4f} > ${self.max_usd:.2f}")
