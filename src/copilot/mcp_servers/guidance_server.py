"""MCP server: semantic search over FINTRAC guidance. Used by the policy agent.

Needs the `rag` extra (fastembed). The embedding model downloads on first use.
Run it: python -m copilot.mcp_servers.guidance_server
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from copilot.config import get_settings
from copilot.data.vectors import vector_literal
from copilot.mcp_servers.common import READ_ONLY, fetch_all, serve

server = MCPServer(
    "guidance",
    instructions="Semantic search over FINTRAC money laundering indicators and STR guidance.",
)

# The embedding model is loaded once, on the first search, because loading it is slow.
_model: Any = None


# Turn the search text into a vector (a list of numbers that captures its meaning).
# Texts with similar meaning get vectors that are close together.
def _embed_query(text: str) -> list[float]:
    global _model
    if _model is None:
        from fastembed import TextEmbedding  # imported lazily: only this server needs it

        _model = TextEmbedding(model_name=get_settings().embedding_model)
    return [float(x) for x in next(iter(_model.query_embed(text)))]


# The one tool: semantic search over the guidance, used by the policy specialist.
@server.tool(annotations=READ_ONLY)
async def search_guidance(
    query: Annotated[str, Field(min_length=3, description="What you are looking for")],
    k: Annotated[int, Field(ge=1, le=10)] = 5,
) -> list[dict[str, Any]]:
    """The k guidance passages closest in meaning to the query, each with its source URL."""
    # Embedding is slow, normal (not async) code. asyncio.to_thread runs it in a separate thread,
    # so the server can still answer other requests meanwhile.
    vector = vector_literal(await asyncio.to_thread(_embed_query, query))
    # `<=>` is pgvector's cosine distance: smaller means closer in meaning.
    # similarity = 1 - distance, so 1.0 means a perfect match.
    return await fetch_all(
        """
        SELECT chunk_id, title, section, source_url, text,
               1 - (embedding <=> %(q)s::vector) AS similarity
        FROM investigation.guidance_chunks
        ORDER BY embedding <=> %(q)s::vector
        LIMIT %(k)s
        """,
        {"q": vector, "k": k},
    )


def main() -> None:
    serve(server, get_settings().mcp_guidance_url)


if __name__ == "__main__":
    main()
