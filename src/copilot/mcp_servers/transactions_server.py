"""MCP server: read-only access to transactions. Used by the transaction analyst
and the money-trail agent (each gets only its own tools; see tools/mcp_bridge.py).

Run it: python -m copilot.mcp_servers.transactions_server
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from copilot.analysis.graph_patterns import build_digraph, cycles_through, fan_profile, guess_shape
from copilot.config import get_settings
from copilot.mcp_servers.common import READ_ONLY, clamp, fetch_all, parse_window, serve

server = MCPServer(
    "transactions",
    instructions=(
        "Read-only access to bank transactions. Account IDs look like '<bank id>-<account "
        "number>'. Windows are ISO timestamps, e.g. 2022-09-01T00:00:00."
    ),
)

AccountId = Annotated[str, Field(description="Account ID, '<bank id>-<account number>'")]
Start = Annotated[str, Field(description="Window start, ISO timestamp")]
End = Annotated[str, Field(description="Window end, ISO timestamp")]
Direction = Literal["in", "out", "both"]

# One row per transaction touching the account, seen from the account's side.
# Self-transfers count once, as outgoing.
ACTIVITY = """
WITH activity AS (
    SELECT t.txn_id, t.ts, t.payment_format,
           'out' AS direction, t.to_account AS counterparty,
           t.amount_paid AS amount, t.payment_currency AS currency
    FROM investigation.transactions t
    WHERE %(want_out)s AND t.from_account = %(account)s
      AND t.ts BETWEEN %(start)s AND %(end)s
    UNION ALL
    SELECT t.txn_id, t.ts, t.payment_format,
           'in' AS direction, t.from_account AS counterparty,
           t.amount_received AS amount, t.receiving_currency AS currency
    FROM investigation.transactions t
    WHERE %(want_in)s AND t.to_account = %(account)s AND t.from_account <> %(account)s
      AND t.ts BETWEEN %(start)s AND %(end)s
)
"""

EDGES = {
    "out": """
        SELECT from_account, to_account, count(*) AS transactions
        FROM investigation.transactions
        WHERE from_account = ANY(%(accounts)s) AND ts BETWEEN %(start)s AND %(end)s
        GROUP BY from_account, to_account
        ORDER BY transactions DESC
        LIMIT %(limit)s
    """,
    "in": """
        SELECT from_account, to_account, count(*) AS transactions
        FROM investigation.transactions
        WHERE to_account = ANY(%(accounts)s) AND ts BETWEEN %(start)s AND %(end)s
        GROUP BY from_account, to_account
        ORDER BY transactions DESC
        LIMIT %(limit)s
    """,
}


def _params(
    account_id: str, window_start: str, window_end: str, direction: Direction = "both", **extra: Any
) -> dict[str, Any]:
    start, end = parse_window(window_start, window_end)
    return {
        "account": account_id,
        "start": start,
        "end": end,
        "want_out": direction in ("out", "both"),
        "want_in": direction in ("in", "both"),
        **extra,
    }


@server.tool(annotations=READ_ONLY)
async def get_account_profile(
    account_id: AccountId, window_start: Start, window_end: End
) -> dict[str, Any]:
    """Counts, number of counterparties, currencies and payment formats for one account in a
    time window."""
    rows = await fetch_all(
        ACTIVITY
        + """
        SELECT count(*) FILTER (WHERE direction = 'out') AS outgoing_count,
               count(*) FILTER (WHERE direction = 'in') AS incoming_count,
               count(DISTINCT counterparty) AS counterparties,
               coalesce(array_agg(DISTINCT currency), '{}') AS currencies,
               coalesce(array_agg(DISTINCT payment_format), '{}') AS payment_formats,
               min(ts) AS first_seen,
               max(ts) AS last_seen
        FROM activity
        """,
        _params(account_id, window_start, window_end),
    )
    return {"account_id": account_id, **rows[0]}


@server.tool(annotations=READ_ONLY)
async def summarize_activity(
    account_id: AccountId,
    window_start: Start,
    window_end: End,
    bucket: Literal["hour", "day"] = "day",
) -> list[dict[str, Any]]:
    """Transaction counts and totals per hour or day, by direction and currency."""
    return await fetch_all(
        ACTIVITY
        + """
        SELECT date_trunc(%(bucket)s, ts) AS period, direction, currency,
               count(*) AS transactions, sum(amount) AS amount
        FROM activity
        GROUP BY 1, 2, 3
        ORDER BY 1, 2, 3
        LIMIT %(limit)s
        """,
        _params(account_id, window_start, window_end, bucket=bucket, limit=clamp(10_000)),
    )


@server.tool(annotations=READ_ONLY)
async def get_transactions(
    account_id: AccountId,
    window_start: Start,
    window_end: End,
    direction: Direction = "both",
    limit: Annotated[int, Field(ge=1, le=500)] = 100,
) -> dict[str, Any]:
    """Individual transactions with their IDs, oldest first. Cite these IDs as evidence."""
    capped = clamp(limit)
    rows = await fetch_all(
        ACTIVITY
        + """
        SELECT txn_id, ts, direction, counterparty, amount, currency, payment_format
        FROM activity
        ORDER BY ts, txn_id
        LIMIT %(limit)s
        """,
        _params(account_id, window_start, window_end, direction, limit=capped + 1),
    )
    return {"transactions": rows[:capped], "truncated": len(rows) > capped}


@server.tool(annotations=READ_ONLY)
async def get_counterparties(
    account_id: AccountId,
    window_start: Start,
    window_end: End,
    direction: Direction = "both",
    limit: Annotated[int, Field(ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    """Who the account pays and is paid by: transaction counts, currencies, first and last
    dates."""
    return await fetch_all(
        ACTIVITY
        + """
        SELECT counterparty, direction, count(*) AS transactions,
               array_agg(DISTINCT currency) AS currencies,
               min(ts) AS first_seen, max(ts) AS last_seen
        FROM activity
        GROUP BY counterparty, direction
        ORDER BY transactions DESC, counterparty
        LIMIT %(limit)s
        """,
        _params(account_id, window_start, window_end, direction, limit=clamp(limit)),
    )


async def _expand(
    account_id: str,
    window_start: str,
    window_end: str,
    direction: Literal["in", "out"],
    max_hops: int,
    max_edges: int,
) -> tuple[list[dict[str, Any]], dict[str, int], bool]:
    """Breadth-first walk of the money flow, one SQL query per hop."""
    start, end = parse_window(window_start, window_end)
    frontier, hops, edges = {account_id}, {account_id: 0}, []
    for hop in range(1, max_hops + 1):
        if not frontier or len(edges) >= max_edges:
            break
        rows = await fetch_all(
            EDGES[direction],
            {
                "accounts": sorted(frontier),
                "start": start,
                "end": end,
                "limit": max_edges - len(edges),
            },
        )
        edges.extend(rows)
        nxt = set()
        for row in rows:
            other = row["to_account"] if direction == "out" else row["from_account"]
            if other not in hops:
                hops[other] = hop
                nxt.add(other)
        frontier = nxt
    return edges, hops, len(edges) >= max_edges


@server.tool(annotations=READ_ONLY)
async def trace_paths(
    account_id: AccountId,
    window_start: Start,
    window_end: End,
    direction: Literal["in", "out"] = "out",
    max_hops: Annotated[int, Field(ge=1, le=3)] = 3,
    max_edges: Annotated[int, Field(ge=10, le=500)] = 300,
) -> dict[str, Any]:
    """Follow funds out of (or into) an account hop by hop. Returns the edges and each
    account's hop distance."""
    edges, hops, truncated = await _expand(
        account_id, window_start, window_end, direction, max_hops, clamp(max_edges)
    )
    return {"edges": edges, "hops": hops, "truncated": truncated}


@server.tool(annotations=READ_ONLY)
async def find_cycles(
    account_id: AccountId,
    window_start: Start,
    window_end: End,
    max_length: Annotated[int, Field(ge=2, le=8)] = 6,
) -> dict[str, Any]:
    """Loops of funds that return to the account, plus a heuristic shape hint (a hint, not a
    verdict)."""
    out_edges, _, truncated = await _expand(
        account_id, window_start, window_end, "out", max_length, clamp(400)
    )
    in_edges, _, _ = await _expand(account_id, window_start, window_end, "in", 1, clamp(200))
    graph = build_digraph(
        (e["from_account"], e["to_account"], int(e["transactions"]))
        for e in [*out_edges, *in_edges]
    )
    return {
        "cycles": cycles_through(graph, account_id, max_len=max_length),
        "shape_hint": guess_shape(graph, account_id).value,
        "fan": fan_profile(graph, account_id),
        "edges_examined": graph.number_of_edges(),
        "truncated": truncated,
    }


def main() -> None:
    serve(server, get_settings().mcp_transactions_url)


if __name__ == "__main__":
    main()
