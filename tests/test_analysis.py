# Tests for the plain-code analysis: graph patterns, name matching and the alert helpers.
# Tiny hand-made graphs make each expected answer easy to check by eye.
from copilot.analysis.graph_patterns import build_digraph, cycles_through, fan_profile, guess_shape
from copilot.analysis.name_matching import WatchEntry, screen
from copilot.data.alerts import central_account, rule_reason
from copilot.schemas import Typology


# A -> B -> C -> A is a cycle; the extra edge C -> D is not part of it.
def test_cycles_through_rotates_to_start_at_the_account():
    graph = build_digraph([("A", "B", 1), ("B", "C", 1), ("C", "A", 2), ("C", "D", 1)])
    assert cycles_through(graph, "A") == [["A", "B", "C"]]
    assert guess_shape(graph, "A") is Typology.CYCLE


# 6 receivers (or senders) is above the default threshold of 5, so the hub counts as a fan.
def test_fan_out_and_fan_in():
    fan_out = build_digraph([("hub", f"r{i}", 1) for i in range(6)])
    assert guess_shape(fan_out, "hub") is Typology.FAN_OUT
    fan_in = build_digraph([(f"s{i}", "hub", 1) for i in range(6)])
    assert guess_shape(fan_in, "hub") is Typology.FAN_IN
    assert fan_profile(fan_in, "hub") == {"in_degree": 6, "out_degree": 0}


# src pays 5 middle accounts, and all 5 pay the same sink.
def test_scatter_gather():
    edges = [("src", f"m{i}", 1) for i in range(5)] + [(f"m{i}", "sink", 1) for i in range(5)]
    assert guess_shape(build_digraph(edges), "src") is Typology.SCATTER_GATHER


def test_repeated_edges_add_up():
    graph = build_digraph([("A", "B", 2), ("A", "B", 3)])
    assert graph["A"]["B"]["count"] == 5


# A one-letter spelling change still matches; swapped word order still matches; an unrelated
# name does not match at all.
def test_screen_catches_near_misses_and_ignores_strangers():
    watchlist = [
        WatchEntry("WL-1", "Jonathan Mbeki", ("J. Mbeki",)),
        WatchEntry("WL-2", "Maria Gonzalez"),
    ]
    hits = screen("Jonathon Mbeki", watchlist)
    assert [h.entry_id for h in hits] == ["WL-1"]
    assert hits[0].score >= 85
    assert screen("Mbeki Jonathan", watchlist)[0].entry_id == "WL-1", "word order is ignored"
    assert screen("Priya Raman", watchlist) == []


# The alert lands on the hub of a fan, and on the first sender of a cycle.
def test_central_account():
    fan_out = [("hub", "a"), ("hub", "b"), ("hub", "c")]
    assert central_account(fan_out, Typology.FAN_OUT) == "hub"
    fan_in = [("a", "hub"), ("b", "hub"), ("c", "hub")]
    assert central_account(fan_in, Typology.FAN_IN) == "hub"
    cycle = [("x", "y"), ("y", "z"), ("z", "x")]
    assert central_account(cycle, Typology.CYCLE) == "x"


# The reason depends only on activity counts: there is no label argument at all.
def test_rule_reason_never_uses_the_label():
    assert rule_reason(transactions=5, counterparties=12) == "many_counterparties"
    assert rule_reason(transactions=25, counterparties=3) == "high_velocity"
    assert rule_reason(transactions=2, counterparties=1) == "unusual_activity"
