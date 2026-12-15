"""Week 0: pause a graph for a person with interrupt(). No model and no API key needed.

Follows the LangGraph human-in-the-loop guide
(https://docs.langchain.com/oss/python/langgraph/interrupts) with a small version of this
project's own human_review step (src/copilot/graph/build.py).

    START -> draft -> human_review -> finish -> END
                        ^     |
                        +-----+   (the answer was not a valid choice: ask again)

What to watch for when you run it:
1. The run stops inside human_review and hands you the draft: the interrupt's "payload".
2. Your answer goes back with Command(resume=...) and becomes interrupt()'s return value.
3. "human_review: node started" prints twice for every question. On resume, LangGraph runs
   the paused node again from its first line. That is why code before interrupt() must not
   have side effects, such as writing to a database.

Run:    python learning/week0_langgraph_interrupt.py [account_id]
"""

from __future__ import annotations

import sys
from typing import Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

ACCOUNTS = {
    "011-8000A1B2C": {"txns_this_week": 48, "usual_txns_per_week": 6, "new_counterparties": 31},
    "001-80021C3D4": {"txns_this_week": 9, "usual_txns_per_week": 8, "new_counterparties": 0},
}

# The answers the person may give, and the case status each one leads to.
OUTCOMES = {"escalate": "escalated", "close": "closed"}


# The state: one key for each thing a node produces. total=False: keys may be missing at first.
class CaseState(TypedDict, total=False):
    account_id: str
    stats: dict
    recommendation: str
    decision: str


# Node 1: a rule-based stand-in for the writer agent. It drafts a recommendation from the
# account's stats: escalate on a big jump in activity or many new counterparties.
def draft(state: CaseState) -> dict:
    stats = ACCOUNTS.get(state["account_id"], {})
    spike = stats.get("txns_this_week", 0) > 3 * stats.get("usual_txns_per_week", 1)
    many_new = stats.get("new_counterparties", 0) > 10
    recommendation = "escalate" if spike or many_new else "close"
    print(f"draft: recommends {recommendation}")
    return {"stats": stats, "recommendation": recommendation}


# Node 2: stop and wait for a person.
def human_review(state: CaseState) -> dict:
    # Runs twice for each answer: once before the pause, and again on resume.
    print("human_review: node started")
    # interrupt() saves the state and stops the run. Its argument (the payload) is handed to
    # whoever runs the graph, so it must be plain JSON data. On resume, interrupt() returns the
    # person's answer. Never wrap interrupt() in a broad try/except: the pause works by raising
    # an exception, and catching it would swallow the pause.
    answer = interrupt(
        {
            "question": f"Escalate or close account {state['account_id']}?",
            "recommendation": state["recommendation"],
            "stats": state["stats"],
            "choices": list(OUTCOMES),
        }
    )
    print(f"human_review: got {answer!r}")
    return {"decision": str(answer).strip().lower()}


# After human_review: a valid answer goes on to finish; anything else asks again. The guide's
# rule: one interrupt() per node run, and loop through an edge, never a `while` inside the node.
def route_after_review(state: CaseState) -> Literal["finish", "human_review"]:
    return "finish" if state.get("decision") in OUTCOMES else "human_review"


# Node 3: the end of the case. In the project, this is where the decision would be recorded.
def finish(state: CaseState) -> dict:
    print(f"finish: case {OUTCOMES[state['decision']]}")
    return {}


# Build the graph. A checkpointer is required for interrupt(): it is where the paused state is
# kept. InMemorySaver keeps it in this process only; the project can use Postgres instead
# (CHECKPOINTER=postgres), so a paused case survives a restart.
builder = StateGraph(CaseState)
builder.add_node("draft", draft)
builder.add_node("human_review", human_review)
builder.add_node("finish", finish)
builder.add_edge(START, "draft")
builder.add_edge("draft", "human_review")
builder.add_conditional_edges("human_review", route_after_review, ["finish", "human_review"])
builder.add_edge("finish", END)
graph = builder.compile(checkpointer=InMemorySaver())


# Start a case, then keep asking the person until the graph stops pausing.
def main() -> None:
    account_id = sys.argv[1] if len(sys.argv) > 1 else "011-8000A1B2C"
    # The thread id names this run's saved state. Resuming needs the same id; a new id would
    # start a fresh run with an empty state.
    config = {"configurable": {"thread_id": f"case-{account_id}"}}

    # version="v2" returns an object with .value (the state) and .interrupts (the pauses).
    result = graph.invoke({"account_id": account_id}, config, version="v2")

    while result.interrupts:
        payload = result.interrupts[0].value
        # get_state(config).next names the node the run is paused in.
        print(f"\n-- paused in {graph.get_state(config).next[0]} --")
        print(f"{payload['question']} Draft says: {payload['recommendation']}.")
        print(f"Stats: {payload['stats']}")
        try:
            answer = input(f"Your decision {payload['choices']}: ")
        except EOFError:  # no keyboard input, e.g. when run from a script
            print("\nNo answer: the case stays paused.")
            return
        print()
        # Resume the same thread. The answer becomes interrupt()'s return value.
        result = graph.invoke(Command(resume=answer), config, version="v2")

    print(f"\nDone. Decision: {result.value['decision']}")


if __name__ == "__main__":
    main()
