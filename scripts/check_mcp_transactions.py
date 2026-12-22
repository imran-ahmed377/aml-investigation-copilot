"""Call every tool on the running transactions MCP server, time it on the real data, and check
that no answer carries a label.

    make mcp-transactions    # terminal 1: start the server (port 8101)
    make mcp-check           # terminal 2: run this script

This is the week 1 check in TASKS.md. It talks to the server over HTTP, exactly like the agents
will, and tries three kinds of test case:
- a few real alerts: the accounts and windows the agents will actually get;
- the busiest account over the whole loaded data: the worst case an agent could ask for;
- one bad call (a window that ends before it starts), which must come back as an error message
  the agent can read and act on.

The script picks its test cases as agent_reader, the same database role the server uses, so it
cannot see labels either. It exits with 1 if a call fails, a tool is not marked read-only, or an
answer contains a label word. Slow calls are listed, not failed: whether one needs an index is
your call.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import sys
import time
from typing import Any
from urllib.parse import urlparse

import psycopg
from mcp import Client

from copilot.config import get_settings
from copilot.tools.mcp_bridge import ALLOWLIST

# Every transactions tool some agent is allowed to use. Taken from the bridge's allowlist, so
# this list can never drift from what the agents really get.
EXPECTED_TOOLS = sorted(
    {name for key, names in ALLOWLIST.values() if key == "transactions" for name in names}
)

# Words that only the eval schema (the answers) uses. If one shows up in a tool's answer, a label
# has leaked. The real guarantee is the database role (tests/test_db_roles.py); this is a second
# look at what actually comes back over the wire.
LABEL_WORDS = ("laundering", "typology", "attempt_id", "alert_truth")

# The first few alerts: real accounts with the windows agents will be given.
ALERTS_SQL = """
SELECT alert_id, account_id, window_start, window_end
FROM investigation.alerts
ORDER BY alert_id
LIMIT %(n)s
"""

# The account that sent the most payments, over all the loaded days. Asking about it for the
# whole data range is the heaviest request a tool can get, so it shows the slowest case.
BUSIEST_SQL = """
SELECT from_account, count(*) AS payments
FROM investigation.transactions
GROUP BY from_account
ORDER BY payments DESC
LIMIT 1
"""
RANGE_SQL = "SELECT min(ts), max(ts) FROM investigation.transactions"


# Is anything listening on the server's port? Checked first, because a missing server otherwise
# ends in a long traceback deep inside the HTTP library instead of a clear message.
def server_is_up(url: str) -> bool:
    parts = urlparse(url)
    try:
        with socket.create_connection((parts.hostname, parts.port or 80), timeout=2):
            return True
    except OSError:
        return False


# Read the test cases from the database. Each case is a label for the printout plus the three
# arguments every transactions tool takes: an account and a time window (ISO text).
async def pick_cases(n_alerts: int) -> list[tuple[str, dict[str, str]]]:
    url = get_settings().agent_database_url
    async with await psycopg.AsyncConnection.connect(url) as conn:
        alerts = await (await conn.execute(ALERTS_SQL, {"n": n_alerts})).fetchall()
        busiest, payments = await (await conn.execute(BUSIEST_SQL)).fetchone()
        first, last = await (await conn.execute(RANGE_SQL)).fetchone()
    cases = [
        (alert_id, window_args(account, start, end)) for alert_id, account, start, end in alerts
    ]
    cases.append((f"busiest account ({payments:,} payments)", window_args(busiest, first, last)))
    return cases


# The three arguments, in the form the tools expect.
def window_args(account: str, start: Any, end: Any) -> dict[str, str]:
    return {"account_id": account, "window_start": start.isoformat(), "window_end": end.isoformat()}


# Call one tool and time it. The time includes the trip over HTTP, because that is what an agent
# waits for. Returns the seconds, the error text (None if it worked) and the answer itself.
async def timed_call(
    client: Client, tool: str, arguments: dict[str, Any]
) -> tuple[float, str | None, Any]:
    started = time.perf_counter()
    result = await client.call_tool(tool, arguments)
    seconds = time.perf_counter() - started
    # An MCP result holds text blocks and, for JSON answers, structured_content. Plain return
    # values (like a list) come wrapped as {"result": ...}, so unwrap them, as the bridge does.
    text = "\n".join(b.text for b in result.content if getattr(b, "type", None) == "text")
    if result.is_error:
        return seconds, text or "error without a message", None
    payload = result.structured_content if result.structured_content is not None else text
    if isinstance(payload, dict) and set(payload) == {"result"}:
        payload = payload["result"]
    return seconds, None, payload


# How many results an answer holds, for the printout. Lists count their rows; the dict answers
# keep their results under one known key (find_cycles counts cycles); the profile is one result.
def count_results(payload: Any) -> int:
    if isinstance(payload, list):
        return len(payload)
    for key in ("transactions", "edges", "cycles"):
        if isinstance(payload, dict) and key in payload:
            return len(payload[key])
    return 1


# The label words found anywhere in an answer: in its keys or its values.
def label_words_in(payload: Any) -> list[str]:
    text = json.dumps(payload).lower()
    return [word for word in LABEL_WORDS if word in text]


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=get_settings().mcp_transactions_url)
    parser.add_argument("--alerts", type=int, default=5, help="how many alerts to try")
    parser.add_argument("--slow", type=float, default=1.0, help="seconds that count as slow")
    args = parser.parse_args()

    if not server_is_up(args.url):
        print(
            f"No server at {args.url}. Start it first, in another terminal: make mcp-transactions"
        )
        return 1
    cases = await pick_cases(args.alerts)
    problems: list[str] = []
    slow: list[str] = []
    # The slowest time seen for each tool, for the summary at the end.
    worst: dict[str, float] = {}

    async with Client(args.url) as client:
        # 1) The server must offer every tool the agents are allowed, each marked read-only.
        # The bridge would refuse a tool without read_only_hint, so catch that here first.
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        print(f"Server at {args.url} offers {len(tools)} tools: {', '.join(sorted(tools))}")
        for name in EXPECTED_TOOLS:
            if name not in tools:
                problems.append(f"{name}: missing from the server")
        for name, tool in tools.items():
            if not (tool.annotations and tool.annotations.read_only_hint):
                problems.append(f"{name}: not marked read-only")

        # 2) Every tool on every case. All six tools take the same three arguments; the rest
        # keep their defaults (for trace_paths: 3 hops out, up to 300 edges).
        for label, arguments in cases:
            print(
                f"\n{label}: {arguments['account_id']}, "
                f"{arguments['window_start']} to {arguments['window_end']}"
            )
            for name in sorted(tools):
                seconds, error, payload = await timed_call(client, name, arguments)
                worst[name] = max(worst.get(name, 0.0), seconds)
                if error:
                    problems.append(f"{name} on {label}: {error}")
                    print(f"  {name:<22} {seconds:6.2f}s  ERROR: {error}")
                    continue
                note = ""
                if seconds > args.slow:
                    slow.append(f"{name} on {label}: {seconds:.2f}s")
                    note = "  SLOW"
                if found := label_words_in(payload):
                    problems.append(f"{name} on {label}: label words in the answer: {found}")
                    note += f"  LABEL WORDS {found}"
                n = count_results(payload)
                plural = "" if n == 1 else "s"
                print(f"  {name:<22} {seconds:6.2f}s  {n:>4} result{plural}{note}")

        # 3) A bad call must come back as an error the agent can read (a ToolError), not as a
        # hidden crash. MCP SDK 2.x hides the text of any other kind of exception.
        bad = {**cases[0][1], "window_end": "2022-08-01T00:00:00"}
        _, error, _ = await timed_call(client, "get_transactions", bad)
        if error and "before" in error:
            print(f"\nBad window: the agent gets a readable error ({error!r})")
        else:
            problems.append(f"bad window: expected a readable error, got {error!r}")

    # 4) Summary: the slowest time per tool, then anything to look at.
    print("\nSlowest call per tool:")
    for name, seconds in sorted(worst.items(), key=lambda item: -item[1]):
        print(f"  {name:<22} {seconds:6.2f}s")
    if slow:
        print(f"\nSlower than {args.slow}s (an index might help):")
        print("\n".join(f"  {line}" for line in slow))
    if problems:
        print("\nPROBLEMS:")
        print("\n".join(f"  {line}" for line in problems))
        return 1
    print("\nAll tools answered, none is missing, all are read-only and no answer has a label.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
