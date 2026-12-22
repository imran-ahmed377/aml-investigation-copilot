"""MCP server: customer profiles and watchlist screening. Used by the screener.

Run it: python -m copilot.mcp_servers.screening_server
"""

from __future__ import annotations

import time
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from copilot.analysis.name_matching import WatchEntry, screen
from copilot.config import get_settings
from copilot.mcp_servers.common import READ_ONLY, fetch_all, serve

server = MCPServer(
    "screening",
    instructions="Read-only customer profiles and fuzzy watchlist screening.",
)

# The watchlist is small and rarely changes, so keep it in memory for 5 minutes instead of
# reading it from the database on every call. _cache holds (time loaded, entries).
_WATCHLIST_TTL_SECONDS = 300
_cache: tuple[float, list[WatchEntry]] | None = None


async def _watchlist() -> list[WatchEntry]:
    global _cache
    # Reload when there is no cache yet, or when it is older than the TTL ("time to live").
    if _cache is None or time.monotonic() - _cache[0] > _WATCHLIST_TTL_SECONDS:
        rows = await fetch_all("SELECT entry_id, name, aliases FROM investigation.watchlist", {})
        entries = [WatchEntry(r["entry_id"], r["name"], tuple(r["aliases"] or ())) for r in rows]
        _cache = (time.monotonic(), entries)
    return _cache[1]


# Tool 1: what the bank knows about the customer (KYC = "know your customer"). The screener
# compares this with the real activity.
@server.tool(annotations=READ_ONLY)
async def get_customer(
    account_id: Annotated[str, Field(description="Account ID, '<bank id>-<account number>'")],
) -> dict[str, Any]:
    """The customer's KYC profile: name, country, occupation, expected monthly volume (in US
    dollars), risk rating."""
    rows = await fetch_all(
        """
        SELECT account_id, full_name, country, occupation, expected_monthly_volume,
               risk_rating, onboarded_on
        FROM investigation.customers
        WHERE account_id = %(account)s
        """,
        {"account": account_id},
    )
    # Answer "not found" instead of failing, so the model can say so in a finding.
    return rows[0] if rows else {"found": False, "account_id": account_id}


# Tool 2: fuzzy name matching. The scoring is plain code (analysis/name_matching.py).
@server.tool(annotations=READ_ONLY)
async def screen_name(
    name: str,
    threshold: Annotated[float, Field(ge=50, le=100)] = 85.0,
    limit: Annotated[int, Field(ge=1, le=20)] = 5,
) -> list[dict[str, Any]]:
    """Fuzzy-match a name against the watchlist (names and aliases, word order ignored).
    Scores run 0-100."""
    matches = screen(name, await _watchlist(), threshold=threshold, limit=limit)
    return [match.model_dump() for match in matches]


def main() -> None:
    serve(server, get_settings().mcp_screening_url)


if __name__ == "__main__":
    main()
