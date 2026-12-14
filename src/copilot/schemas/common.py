"""Names and enums shared by every schema."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

# The four specialist names. As a Literal type, Pydantic rejects any other name, so a model
# cannot invent a fifth specialist.
SpecialistName = Literal["transaction_analyst", "money_trail", "screener", "policy"]

# The same four names as a tuple, for code that needs to loop over them.
SPECIALISTS: tuple[SpecialistName, ...] = (
    "transaction_analyst",
    "money_trail",
    "screener",
    "policy",
)


# A laundering "shape" (typology). StrEnum members are also plain strings, so they turn into
# JSON and compare with text easily.
class Typology(StrEnum):
    """The eight laundering patterns modelled in the IBM dataset, plus NONE."""

    FAN_IN = "fan_in"
    FAN_OUT = "fan_out"
    CYCLE = "cycle"
    SCATTER_GATHER = "scatter_gather"
    GATHER_SCATTER = "gather_scatter"
    BIPARTITE = "bipartite"
    STACK = "stack"
    RANDOM = "random"
    NONE = "none"

    @classmethod
    def from_label(cls, label: str) -> Typology:
        """Map labels such as 'FAN-OUT' or 'Scatter-Gather' to a Typology (NONE if unknown)."""
        # Normalise the label: "Scatter-Gather" becomes "scatter_gather".
        key = label.strip().lower().replace("-", "_").replace(" ", "_")
        # Return the matching member, or NONE for anything we do not know, instead of crashing.
        return cls(key) if key in cls._value2member_map_ else cls.NONE
