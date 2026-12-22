"""Pure graph helpers for the money-trail tools. No database, easy to test.

The MCP server pulls a small subgraph with SQL; these functions find cycles and
describe the shape of the flow around one account.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import islice

import networkx as nx

from copilot.schemas import Typology


# A "directed graph": accounts are nodes, and an arrow A -> B means A sent money to B.
# Payments from an account to itself are left out. They move no money between accounts, but they
# would look like a one-account loop (a "cycle") and add 1 to both fan counts. In HI-Small, 74%
# of the accounts that send money have paid themselves at least once, so with them almost every
# account looked like a cycle.
def build_digraph(edges: Iterable[tuple[str, str, int]]) -> nx.DiGraph:
    """Edges are (from_account, to_account, transaction_count); repeated pairs add up.
    Self-transfers (from_account == to_account) are skipped."""
    graph = nx.DiGraph()
    for source, target, count in edges:
        if source == target:
            continue
        if graph.has_edge(source, target):
            graph[source][target]["count"] += count
        else:
            graph.add_edge(source, target, count=count)
    return graph


# The longest money loop to look for, counted in accounts. The longest cycle attempt in HI-Small
# has 12 accounts, and 20 of its 54 have more than 6, so the old limit of 6 missed many. Searching
# this far stays cheap: the find_cycles tool's graph holds at most 600 edges, and even for the
# busiest accounts the search took a few milliseconds.
MAX_CYCLE_LENGTH = 12


# A cycle means money comes back to where it started (A -> B -> C -> A), a classic laundering
# sign.
def cycles_through(
    graph: nx.DiGraph, node: str, max_len: int = MAX_CYCLE_LENGTH, limit: int = 20
) -> list[list[str]]:
    """Simple cycles of at most `max_len` accounts that pass through `node`, rotated to start
    there."""
    if node not in graph:
        return []
    # A generator: cycles are found one at a time, and islice stops after `limit`, so a large
    # graph cannot make this run forever.
    found = (cycle for cycle in nx.simple_cycles(graph, length_bound=max_len) if node in cycle)
    rotated = []
    for cycle in islice(found, limit):
        # Rotate each cycle so it starts at our account: [B, C, A] becomes [A, B, C].
        i = cycle.index(node)
        rotated.append(cycle[i:] + cycle[:i])
    return rotated


# How many accounts send money to this one (in) and receive money from it (out).
def fan_profile(graph: nx.DiGraph, node: str) -> dict[str, int]:
    if node not in graph:
        return {"in_degree": 0, "out_degree": 0}
    return {"in_degree": graph.in_degree(node), "out_degree": graph.out_degree(node)}


# Scatter-gather: the money splits into many accounts, then comes back together in one.
def _scatter_gather(graph: nx.DiGraph, node: str, fan_threshold: int) -> bool:
    """node fans out to intermediates whose funds converge on one account."""
    middles = list(graph.successors(node))
    if len(middles) < fan_threshold:
        return False
    # Count, for each account two steps away, how many of the middle accounts pay into it.
    sinks: dict[str, int] = {}
    for middle in middles:
        for sink in graph.successors(middle):
            if sink != node:
                sinks[sink] = sinks.get(sink, 0) + 1
    return any(count >= fan_threshold for count in sinks.values())


# Check the most specific patterns first (cycle, scatter-gather), then the simple fans.
# "fan_threshold" is how many accounts count as "many" (5 by default). max_cycle_len is passed on
# to cycles_through, so the hint looks for the same loops as the tool that reports them.
def guess_shape(
    graph: nx.DiGraph, node: str, fan_threshold: int = 5, max_cycle_len: int = MAX_CYCLE_LENGTH
) -> Typology:
    """A heuristic hint for the money-trail agent, not a verdict."""
    # An account with no payments to or from other accounts is not in the graph at all (no
    # activity in the window, or only payments to itself). It has no shape. Without this check
    # _scatter_gather crashes, and the agent gets a tool error with no explanation.
    if node not in graph:
        return Typology.NONE
    if cycles_through(graph, node, max_len=max_cycle_len, limit=1):
        return Typology.CYCLE
    if _scatter_gather(graph, node, fan_threshold):
        return Typology.SCATTER_GATHER
    profile = fan_profile(graph, node)
    fan_in = profile["in_degree"] >= fan_threshold
    fan_out = profile["out_degree"] >= fan_threshold
    if fan_in and fan_out:
        return Typology.GATHER_SCATTER
    if fan_out:
        return Typology.FAN_OUT
    if fan_in:
        return Typology.FAN_IN
    return Typology.NONE
