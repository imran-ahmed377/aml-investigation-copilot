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

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

_pool: AsyncConnectionPool | None = None
_pool_lock = asyncio.Lock()


async def _configure(conn: AsyncConnection) -> None:
    await conn.execute("SET default_transaction_read_only = on")
    await conn.execute("SET statement_timeout = '5s'")


async def get_pool() -> AsyncConnectionPool:
    global _pool
    async with _pool_lock:
        if _pool is None:
            pool = AsyncConnectionPool(
                get_settings().agent_database_url,
                kwargs={"autocommit": True, "row_factory": dict_row},
                configure=_configure,
                min_size=1,
                max_size=5,
                open=False,
            )
            await pool.open()
            _pool = pool
    return _pool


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
    pool = await get_pool()
    try:
        async with pool.connection() as conn:
            cursor = await conn.execute(sql, params)
            rows = await cursor.fetchall()
    except QueryCanceled as exc:
        raise ToolError("The query took too long. Narrow the time window or the limit.") from exc
    return [jsonable(row) for row in rows]


def clamp(value: int, upper: int | None = None) -> int:
    """Keep a requested row count between 1 and the configured ceiling."""
    ceiling = upper if upper is not None else get_settings().query_row_limit
    return max(1, min(int(value), ceiling))


def parse_window(window_start: str, window_end: str) -> tuple[datetime, datetime]:
    try:
        start, end = datetime.fromisoformat(window_start), datetime.fromisoformat(window_end)
    except ValueError as exc:
        raise ToolError("Windows must be ISO timestamps, e.g. 2022-09-01T00:00:00") from exc
    if end < start:
        raise ToolError("window_end is before window_start")
    return start, end


def serve(server: MCPServer, url: str) -> None:
    """Run a server over streamable HTTP on the port in its configured URL."""
    port = urlparse(url).port or 80
    server.run(
        transport="streamable-http",
        host=get_settings().mcp_host,
        port=port,
        stateless_http=True,
    )
