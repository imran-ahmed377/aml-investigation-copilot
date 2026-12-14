"""What every MCP server shares: a read-only connection pool, limits and the runner.

Three layers keep agents read-only, so no single mistake can open a write path:
1. the agent_reader database role (read-only, no access to the eval schema),
2. read-only sessions with a statement timeout, set again here,
3. tools marked read_only_hint, which the bridge checks before an agent gets them.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from psycopg import AsyncConnection
from psycopg.errors import QueryCanceled
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from copilot.config import get_settings

# Every tool is registered with these annotations. They tell the client: this tool only
# reads, never changes anything, and gives the same answer for the same input.
# The bridge refuses any tool that does not say read_only_hint=True.
READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

# One shared pool of database connections per server process, created on first use.
# The lock stops two requests from creating two pools at the same time.
_pool: AsyncConnectionPool | None = None
_pool_lock = asyncio.Lock()


# Runs on every new connection: make the session read-only, and stop any query after
# 5 seconds, so a heavy query cannot freeze the database.
async def _configure(conn: AsyncConnection) -> None:
    await conn.execute("SET default_transaction_read_only = on")
    await conn.execute("SET statement_timeout = '5s'")


# Create the pool the first time it is needed, then return the same pool every time.
# It connects as agent_reader, the role that cannot read labels or write anything.
async def get_pool() -> AsyncConnectionPool:
    global _pool
    async with _pool_lock:
        if _pool is None:
            pool = AsyncConnectionPool(
                get_settings().agent_database_url,
                # dict_row: each row comes back as a dict ({"column": value}), easy to turn into
                # JSON.
                kwargs={"autocommit": True, "row_factory": dict_row},
                configure=_configure,
                min_size=1,
                max_size=5,
                open=False,
            )
            await pool.open()
            _pool = pool
    return _pool


# Calls itself on dicts and lists, so values nested inside are converted too.
def jsonable(value: Any) -> Any:
    """Make database values safe for JSON: Decimal -> float, dates -> ISO strings."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [jsonable(item) for item in value]
    return value


async def fetch_all(sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Run a read-only query. Only ToolError messages reach the model; MCP SDK 2.x hides the
    text of any other exception, so explain the failures an agent can act on."""
    # Borrow a connection, run the query with its parameters, and give the connection back.
    # Parameters (%(name)s in the SQL) are sent separately from the SQL text, so a value can
    # never change the query itself. This blocks SQL injection.
    pool = await get_pool()
    try:
        async with pool.connection() as conn:
            cursor = await conn.execute(sql, params)
            rows = await cursor.fetchall()
    # The 5-second timeout fired. Turn it into a ToolError: the model sees the message and can
    # try again with a smaller request.
    except QueryCanceled as exc:
        raise ToolError("The query took too long. Narrow the time window or the limit.") from exc
    return [jsonable(row) for row in rows]


# Every tool that returns rows uses this, so an agent can never ask for too many rows.
def clamp(value: int, upper: int | None = None) -> int:
    """Keep a requested row count between 1 and the configured ceiling."""
    ceiling = upper if upper is not None else get_settings().query_row_limit
    return max(1, min(int(value), ceiling))


# Check the time window the model sent. Bad input becomes a ToolError with a helpful
# message, so the model can fix its call.
def parse_window(window_start: str, window_end: str) -> tuple[datetime, datetime]:
    try:
        start, end = datetime.fromisoformat(window_start), datetime.fromisoformat(window_end)
    except ValueError as exc:
        raise ToolError("Windows must be ISO timestamps, e.g. 2022-09-01T00:00:00") from exc
    if end < start:
        raise ToolError("window_end is before window_start")
    return start, end


# Each server takes its port from its URL in the settings, e.g. :8101 for transactions.
# stateless_http=True: every request stands alone, with no session to keep in memory.
def serve(server: MCPServer, url: str) -> None:
    """Run a server over streamable HTTP on the port in its configured URL."""
    port = urlparse(url).port or 80
    server.run(
        transport="streamable-http",
        host=get_settings().mcp_host,
        port=port,
        stateless_http=True,
    )
