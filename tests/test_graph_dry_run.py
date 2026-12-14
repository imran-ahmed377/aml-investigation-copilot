"""The whole orchestration with fake agents: parallel rounds, the reviewer loop, the pause for
a human, and resuming. If this test passes, the graph wiring is sound."""

import asyncio

from langgraph.types import Command

from copilot.agents.fakes import fake_nodes
from copilot.graph.build import build_graph


# Run the graph until it pauses (or ends), then return the saved state "snapshot".
def run_until_pause(graph, payload, config):
    asyncio.run(graph.ainvoke(payload, config))
    return asyncio.run(graph.aget_state(config))


# The main happy path, from alert to human decision.
def test_suspicious_alert_is_escalated_after_one_review_loop(suspicious_alert):
    graph = build_graph(fake_nodes())
    config = {"configurable": {"thread_id": "t-suspicious"}}

    snapshot = run_until_pause(graph, {"alert": suspicious_alert}, config)

    assert snapshot.interrupts, "the run should pause for human review"
    state = snapshot.values
    # All four specialists wrote to the ledger, and no ID appears twice.
    ids = [entry.id for entry in state["ledger"]]
    assert {"TXN-01", "SCR-01", "TRL-01", "POL-01"} <= set(ids)
    assert len(ids) == len(set(ids)), "ledger IDs must be unique"
    # Two reviews: the first draft has the fake writer's planted mistake, the second is clean.
    assert state["review_rounds"] == 2, "the fake writer's first draft is sent back once"
    assert state["review"].passed
    assert state["draft"].recommendation == "escalate"
    assert state["draft"].typology == "fan_out"

    # Now play the human: resume with "escalate". The graph should run to the end.
    asyncio.run(graph.ainvoke(Command(resume={"action": "escalate"}), config))
    final = asyncio.run(graph.aget_state(config))
    assert not final.next, "the run should be finished"
    assert final.values["status"] == "escalated"


# A normal alert gets a "close" recommendation.
def test_normal_alert_is_closed(normal_alert):
    graph = build_graph(fake_nodes())
    config = {"configurable": {"thread_id": "t-normal"}}
    snapshot = run_until_pause(graph, {"alert": normal_alert}, config)
    assert snapshot.values["draft"].recommendation == "close"


# "More work" must loop back: new evidence is gathered, then the case pauses for a human again.
def test_more_work_sends_the_case_back_to_the_orchestrator(suspicious_alert):
    graph = build_graph(fake_nodes())
    config = {"configurable": {"thread_id": "t-more-work"}}
    first = run_until_pause(graph, {"alert": suspicious_alert}, config)
    entries_before = len(first.values["ledger"])

    resume = {"action": "more_work", "note": "Check one more hop."}
    second = run_until_pause(graph, Command(resume=resume), config)

    assert second.interrupts, "the case comes back to the investigator"
    assert len(second.values["ledger"]) > entries_before
    assert any("second pass" in entry.claim for entry in second.values["ledger"])


# With a budget of 1 step, the orchestrator uses it up, so the graph must skip the specialists
# and still reach a human, instead of looping or crashing.
def test_step_budget_forces_the_writer(suspicious_alert):
    graph = build_graph(fake_nodes(), max_steps=1)
    config = {"configurable": {"thread_id": "t-budget"}}
    snapshot = run_until_pause(graph, {"alert": suspicious_alert}, config)
    assert snapshot.interrupts, "even out of budget, the case still reaches a human"
    assert snapshot.values.get("ledger", []) == [], "no specialist ran"
