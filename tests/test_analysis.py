# Tests for the plain-code analysis: graph patterns, name matching and the alert helpers.
# Tiny hand-made graphs make each expected answer easy to check by eye.
import random
from datetime import datetime

from copilot.analysis.graph_patterns import (
    MAX_CYCLE_LENGTH,
    build_digraph,
    cycles_through,
    fan_profile,
    guess_shape,
)
from copilot.analysis.name_matching import WatchEntry, screen
from copilot.data.alerts import attempt_window, central_account, pick_clean_partner, rule_reason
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


# A payment to yourself is not a loop and not a counterparty. It is left out of the graph, so it
# cannot make an account look like a cycle or add to its fan counts.
def test_self_transfers_are_left_out():
    graph = build_digraph([("A", "A", 3), ("A", "B", 1), ("B", "C", 1)])
    assert not graph.has_edge("A", "A")
    assert cycles_through(graph, "A") == []
    assert fan_profile(graph, "A") == {"in_degree": 0, "out_degree": 1}
    assert guess_shape(graph, "A") is Typology.NONE


# An account with only self-transfers (or no activity at all) is missing from the graph. Asking
# for its shape must answer "none", not crash: a crash reaches the agent as an unexplained error.
def test_account_missing_from_the_graph_has_no_shape():
    graph = build_digraph([("A", "A", 2)])
    assert "A" not in graph
    assert cycles_through(graph, "A") == []
    assert fan_profile(graph, "A") == {"in_degree": 0, "out_degree": 0}
    assert guess_shape(graph, "A") is Typology.NONE


# A loop through n accounts: A0 -> A1 -> ... -> A(n-1) -> A0.
def loop_of(n: int):
    return build_digraph([(f"A{i}", f"A{(i + 1) % n}", 1) for i in range(n)])


# Loops as long as the longest in HI-Small (12 accounts) are found, and the shape hint agrees.
# A loop of 13 is past the limit, so neither reports it: the limit really bounds the search.
def test_long_cycles_are_found_up_to_the_limit():
    longest = loop_of(MAX_CYCLE_LENGTH)
    assert cycles_through(longest, "A0") == [[f"A{i}" for i in range(MAX_CYCLE_LENGTH)]]
    assert guess_shape(longest, "A0") is Typology.CYCLE
    too_long = loop_of(MAX_CYCLE_LENGTH + 1)
    assert cycles_through(too_long, "A0") == []
    assert guess_shape(too_long, "A0") is Typology.NONE


# A smaller max_cycle_len makes the hint skip longer loops, as the tool's max_length asks.
def test_shape_hint_follows_the_requested_length():
    assert guess_shape(loop_of(7), "A0", max_cycle_len=6) is Typology.NONE
    assert guess_shape(loop_of(7), "A0", max_cycle_len=7) is Typology.CYCLE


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


# The window covers whole days: from midnight the day before the first transaction to midnight
# after the day of the last one, so no time of day hints at when an attempt began.
def test_attempt_window_is_whole_days():
    times = [datetime(2022, 9, 5, 14, 27), datetime(2022, 9, 6, 9, 3)]
    start, end = datetime(2022, 9, 1), datetime(2022, 9, 11)
    assert attempt_window(times, start, end) == (datetime(2022, 9, 4), datetime(2022, 9, 8))


# A window never reaches outside the loaded data (1 to 10 September).
def test_attempt_window_stays_inside_the_data():
    start, end = datetime(2022, 9, 1), datetime(2022, 9, 11)
    early = [datetime(2022, 9, 1, 0, 6)]
    late = [datetime(2022, 9, 10, 23, 50)]
    assert attempt_window(early, start, end) == (datetime(2022, 9, 1), datetime(2022, 9, 3))
    assert attempt_window(late, start, end) == (datetime(2022, 9, 9), datetime(2022, 9, 11))


# A clean partner must be active on a day inside the window and must not have an alert yet.
def test_pick_clean_partner():
    active = {
        datetime(2022, 9, 4): ["used-1", "active-4"],
        datetime(2022, 9, 9): ["outside-window"],
    }
    window = (datetime(2022, 9, 3), datetime(2022, 9, 6))
    rng = random.Random(0)
    assert pick_clean_partner(window, active, {"used-1"}, rng) == "active-4"
    assert pick_clean_partner(window, active, {"used-1", "active-4"}, rng) is None


# `fits` filters the candidates: only an account that passes it can be picked, and if none
# passes there is no partner. build_alerts.py uses this to demand the same alert reason.
def test_pick_clean_partner_respects_fits():
    active = {datetime(2022, 9, 4): ["active-a", "active-b", "active-c"]}
    window = (datetime(2022, 9, 3), datetime(2022, 9, 6))
    rng = random.Random(0)
    assert (
        pick_clean_partner(window, active, set(), rng, fits=lambda a: a == "active-b") == "active-b"
    )
    assert pick_clean_partner(window, active, set(), rng, fits=lambda a: False) is None
