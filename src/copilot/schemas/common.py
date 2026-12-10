"""Names and enums shared by every schema."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

SpecialistName = Literal["transaction_analyst", "money_trail", "screener", "policy"]

SPECIALISTS: tuple[SpecialistName, ...] = (
    "transaction_analyst",
    "money_trail",
    "screener",
    "policy",
)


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
        key = label.strip().lower().replace("-", "_").replace(" ", "_")
        return cls(key) if key in cls._value2member_map_ else cls.NONE
