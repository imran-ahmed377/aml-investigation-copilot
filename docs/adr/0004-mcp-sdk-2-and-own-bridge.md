# 0004: MCP SDK 2.x and our own bridge

Status: accepted
Date: 2026-12-09

## Context

The 2026-07-28 MCP specification moved the protocol to a stateless request/response core. The MCP Python SDK 2.x implements it (`mcp` 2.3.0 reports protocol version 2026-07-28). In the 2.x SDK, `FastMCP` was renamed `MCPServer` and model fields became snake_case.

`langchain-mcp-adapters`, the usual way to load MCP tools into LangChain and LangGraph, requires `mcp<2` in its latest release (0.3.2), and 0.3.1 fails to import against `mcp` 2.x. One environment cannot hold both SDK versions.

## Decision

Use MCP SDK 2.x for both servers and client, and bridge tools into LangChain ourselves in `tools/mcp_bridge.py` (about 80 lines):

- `mcp.Client(server)` lists and calls tools; the server can be a URL or an in-memory `MCPServer` (tests need no network).
- Each MCP tool becomes a LangChain `StructuredTool` whose argument schema is the tool's JSON schema.
- The bridge also does what the adapter would not: a per-agent allowlist, refusing tools not marked read-only, and wrapping results as untrusted data.

## Consequences

- The project targets the current spec, and the bridge is small enough to read in one sitting, which makes it a good thing to explain in an interview.
- We maintain the bridge. When `langchain-mcp-adapters` supports SDK 2.x, compare the two and switch if the adapter covers the allowlist and the read-only check, or keep the bridge and wrap the adapter.
- Each tool call opens a short-lived client connection. With the stateless core that is cheap; revisit if traces show connection overhead.
