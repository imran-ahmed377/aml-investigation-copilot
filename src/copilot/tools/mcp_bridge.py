"""Turns MCP tools into LangChain tools, with a per-agent allowlist.

Why our own bridge: langchain-mcp-adapters 0.3.2 still requires mcp<2, while the
2026-07-28 spec needs MCP SDK 2.x. The bridge is small: list the server's tools,
keep the allowed ones, refuse any tool not marked read-only, and wrap each call.
See docs/adr/0004-mcp-sdk-2-and-own-bridge.md.

`server` can be a URL (production) or an MCPServer object (in-memory, for tests).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.tools import StructuredTool, ToolException
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import Tool

from copilot.config import Settings
from copilot.guardrails.untrusted import wrap_untrusted
from copilot.schemas import SpecialistName

# A server is given as a URL (real runs) or as the server object itself (tests, in memory).
ServerRef = str | MCPServer

# Which server each specialist may use, and which of its tools.
ALLOWLIST: dict[SpecialistName, tuple[str, tuple[str, ...]]] = {
    "transaction_analyst": (
        "transactions",
        ("get_account_profile", "get_transactions", "summarize_activity"),
    ),
    "money_trail": ("transactions", ("get_counterparties", "trace_paths", "find_cycles")),
    "screener": ("screening", ("get_customer", "screen_name")),
    "policy": ("guidance", ("search_guidance",)),
}


# Look up a server's URL by its short name.
def server_url(key: str, settings: Settings) -> str:
    return {
        "transactions": settings.mcp_transactions_url,
        "screening": settings.mcp_screening_url,
        "guidance": settings.mcp_guidance_url,
    }[key]


async def load_tools(server: ServerRef, allowed: Sequence[str]) -> list[StructuredTool]:
    """Fetch the server's tool list and return LangChain tools for the allowed names."""
    # 1) Ask the server which tools it has.
    async with Client(server) as client:
        listed = {tool.name: tool for tool in (await client.list_tools()).tools}
    # 2) Fail loudly if an allowed tool is missing, instead of quietly giving the agent fewer tools.
    missing = [name for name in allowed if name not in listed]
    if missing:
        raise LookupError(f"The MCP server does not offer: {missing}")
    # 3) Keep only the allowed tools, and refuse any that is not marked read-only.
    # A specialist never even sees the other tools.
    tools = []
    for name in allowed:
        tool = listed[name]
        if not (tool.annotations and tool.annotations.read_only_hint):
            raise PermissionError(f"{name} is not marked read-only; agents may not use it")
        tools.append(to_langchain_tool(server, tool))
    return tools


# Wrap one MCP tool as a LangChain tool, so create_agent can give it to the model.
def to_langchain_tool(server: ServerRef, tool: Tool) -> StructuredTool:
    # This runs each time the model calls the tool: open a client, call the tool, close it.
    async def call(**arguments: Any) -> str:
        async with Client(server) as client:
            result = await client.call_tool(tool.name, arguments)
        # Collect the text parts of the result (an MCP result can hold several content blocks).
        text = "\n".join(
            block.text for block in result.content if getattr(block, "type", None) == "text"
        )
        if result.is_error:
            # handle_tool_error=True returns this message to the model instead of crashing.
            raise ToolException(text or f"{tool.name} failed")
        # Prefer the structured (JSON) result. MCP wraps plain return values as {"result": ...};
        # unwrap that so the model sees the value itself.
        payload: Any = result.structured_content if result.structured_content is not None else text
        if isinstance(payload, dict) and set(payload) == {"result"}:
            payload = payload["result"]
        # Last step, always: wrap the output as untrusted data before the model reads it.
        return wrap_untrusted(tool.name, payload)

    # The tool's name, description and input schema come from the server, so the model sees
    # exactly what the server describes.
    return StructuredTool(
        name=tool.name,
        description=tool.description or tool.name,
        args_schema=tool.input_schema,
        coroutine=call,
        handle_tool_error=True,
    )


# The entry point used by the registry: the allowed tools for one specialist.
async def load_agent_tools(agent: SpecialistName, settings: Settings) -> list[StructuredTool]:
    key, names = ALLOWLIST[agent]
    return await load_tools(server_url(key, settings), names)
