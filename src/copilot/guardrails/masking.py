"""Mask personal names before they reach logs or traces. Account IDs stay visible."""

from __future__ import annotations

import re
from collections.abc import Iterable


def mask_name(name: str) -> str:
    """'Jane Smith' -> 'J*** S****'."""
    return " ".join(part[0] + "*" * (len(part) - 1) if part else part for part in name.split(" "))


def mask_names_in_text(text: str, names: Iterable[str]) -> str:
    """Replace every occurrence of each name (case-insensitive) with its masked form."""
    for name in sorted({n for n in names if n.strip()}, key=len, reverse=True):
        text = re.sub(re.escape(name), mask_name(name), text, flags=re.IGNORECASE)
    return text
