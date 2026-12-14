"""Every tool on every project MCP server must be marked read-only, and the allowlist must
only name tools that exist. Listing tools needs no database."""

import asyncio

import pytest
from mcp import Client

from copilot.mcp_servers import guidance_server, screening_server, transactions_server
from copilot.tools.mcp_bridge import ALLOWLIST

# The three real servers, used in memory. Listing their tools does not touch the database.
SERVERS = {
    "transactions": transactions_server.server,
    "screening": screening_server.server,
    "guidance": guidance_server.server,
}


# Connect to a server and return its list of tools.
async def list_tools(server):
    async with Client(server) as client:
        return (await client.list_tools()).tools


# Runs once per server. A new tool without annotations=READ_ONLY makes this test fail.
@pytest.mark.parametrize("key", list(SERVERS))
def test_all_tools_are_read_only(key):
    tools = asyncio.run(list_tools(SERVERS[key]))
    assert tools, f"{key} offers no tools"
    for tool in tools:
        assert tool.annotations and tool.annotations.read_only_hint, tool.name


# Every tool named in the bridge's ALLOWLIST must exist on its server (catches typos/renames).
def test_allowlist_matches_the_servers():
    for agent, (key, names) in ALLOWLIST.items():
        offered = {tool.name for tool in asyncio.run(list_tools(SERVERS[key]))}
        assert set(names) <= offered, f"{agent} is allowed tools its server lacks"
