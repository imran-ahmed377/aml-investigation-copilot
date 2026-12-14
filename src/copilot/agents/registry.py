"""Builds the set of agent nodes: real where asked, fake everywhere else.

    REAL_AGENTS=none                          every agent is fake (no keys, no database)
    REAL_AGENTS=orchestrator,transaction_analyst   switch agents over one at a time
    REAL_AGENTS=all                           the full system

A real specialist needs its MCP server running; see tools/mcp_bridge.py.
"""

from __future__ import annotations

from copilot.agents import fakes
from copilot.agents import orchestrator as orchestrator_agent
from copilot.agents import reviewer as reviewer_agent
from copilot.agents import specialists as specialist_agents
from copilot.agents import writer as writer_agent
from copilot.config import AGENT_NAMES, Settings, get_settings
from copilot.graph.build import AgentNodes
from copilot.llm import orchestrator_model, specialist_model
from copilot.schemas import SPECIALISTS
from copilot.tools.mcp_bridge import load_agent_tools


async def make_nodes(real: frozenset[str], settings: Settings | None = None) -> AgentNodes:
    settings = settings or get_settings()
    # Start with a fake for every agent. Then replace only the ones named in REAL_AGENTS.
    nodes = {name: getattr(fakes, name) for name in AGENT_NAMES}
    if not real:
        return AgentNodes(**nodes)

    # The thinking agents share the strong model. It is created only if one of them is real.
    if real & {"orchestrator", "writer", "reviewer"}:
        strong = orchestrator_model(settings)
        if "orchestrator" in real:
            nodes["orchestrator"] = orchestrator_agent.make_node(
                strong, max_steps=settings.max_steps_per_case
            )
        if "writer" in real:
            nodes["writer"] = writer_agent.make_node(strong)
        if "reviewer" in real:
            nodes["reviewer"] = reviewer_agent.make_node(strong)

    # The specialists share the cheaper model, but each gets its OWN tools, loaded from its MCP
    # server through the allowlist (tools/mcp_bridge.py).
    if real & set(SPECIALISTS):
        fast = specialist_model(settings)
        for name in SPECIALISTS:
            if name in real:
                tools = await load_agent_tools(name, settings)
                nodes[name] = specialist_agents.make_node(name, fast, tools)

    return AgentNodes(**nodes)
