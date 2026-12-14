"""Mask personal names before they reach logs or traces. Account IDs stay visible."""

from __future__ import annotations

import re
from collections.abc import Iterable


# Keep the first letter of each word and replace the rest with stars.
def mask_name(name: str) -> str:
    """'Jane Smith' -> 'J*** S****'."""
    return " ".join(part[0] + "*" * (len(part) - 1) if part else part for part in name.split(" "))


def mask_names_in_text(text: str, names: Iterable[str]) -> str:
    """Replace every occurrence of each name (case-insensitive) with its masked form."""
    # Longest names first, so "Jane Smith" is masked before "Jane" alone could break it apart.
    # re.escape: treat the name as plain text, even if it contains characters like "." or "(".
    for name in sorted({n for n in names if n.strip()}, key=len, reverse=True):
        text = re.sub(re.escape(name), mask_name(name), text, flags=re.IGNORECASE)
    return text
