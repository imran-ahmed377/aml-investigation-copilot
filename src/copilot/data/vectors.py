"""pgvector helpers that need no extra packages."""

from __future__ import annotations

from collections.abc import Iterable


# pgvector accepts a vector written as text, like '[0.1,0.2]'. Six decimals is plenty, and
# keeps the text short.
def vector_literal(values: Iterable[float]) -> str:
    """'[0.1,0.2,...]', for a `%(q)s::vector` query parameter."""
    return "[" + ",".join(f"{float(v):.6f}" for v in values) + "]"
