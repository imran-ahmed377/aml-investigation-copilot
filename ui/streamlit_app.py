"""Investigator screen: pick an alert, watch the agents work, then decide.

Run the API first (make api), then: make ui
TODO(week 5): draw the money-trail graph; stream events instead of polling.
"""

from __future__ import annotations

import os
import time

import httpx
import streamlit as st

# The UI only talks to the API over HTTP. It never touches the graph or the database itself.
API_URL = os.environ.get("API_URL", "http://localhost:8000")
POLL_SECONDS = 1.0

# Streamlit runs this whole file from top to bottom every time something changes on the page.
# st.session_state is how values (like the case ID) survive between those reruns.
st.set_page_config(page_title="AML investigation copilot", layout="wide")
st.title("AML investigation copilot")
st.caption("Synthetic data only. The agents recommend; you decide.")


# Cache the alert list for 30 seconds, so every rerun does not call the API again.
@st.cache_data(ttl=30)
def load_alerts() -> list[dict]:
    return httpx.get(f"{API_URL}/alerts", timeout=10).json()


def get_case(case_id: str) -> dict:
    return httpx.get(f"{API_URL}/cases/{case_id}", timeout=10).json()


# Sidebar: pick an alert from the queue and start a case. The new case ID is kept in
# session_state.
alerts = load_alerts()
labels = {f"{a['alert_id']} · {a['account_id']} · {a['reason']}": a for a in alerts}

with st.sidebar:
    st.header("Alert queue")
    choice = st.selectbox("Alert", list(labels))
    if st.button("Start investigation", type="primary"):
        created = httpx.post(f"{API_URL}/cases", json=labels[choice], timeout=10).json()
        st.session_state["case_id"] = created["case_id"]

# No case yet: show a hint and stop drawing the page here.
case_id = st.session_state.get("case_id")
if not case_id:
    st.info("Pick an alert and start an investigation.")
    st.stop()

# Main area: the case status, then two columns: the event log on the left, and the ledger,
# draft and review on the right.
case = get_case(case_id)
st.subheader(f"Case {case_id}: {case['status']}")
if case.get("error"):
    st.error(case["error"])

left, right = st.columns([1, 2])
with left:
    st.markdown("**What the agents did**")
    for line in case["events"]:
        st.text(line)
with right:
    st.markdown("**Evidence ledger**")
    st.dataframe(
        [
            {"id": e["id"], "agent": e["agent"], "confidence": e["confidence"], "claim": e["claim"]}
            for e in case["ledger"]
        ],
        hide_index=True,
    )
    if case.get("draft"):
        draft = case["draft"]
        st.markdown(f"**Draft report**: recommends `{draft['recommendation']}`")
        for claim in draft["summary"] + draft["red_flags"] + draft["rationale"]:
            st.markdown(f"- {claim['text']} _({', '.join(claim['ledger_ids'])})_")
    if case.get("review"):
        st.markdown("**Reviewer**")
        st.json(case["review"], expanded=False)

# When the graph is paused, show the three decision buttons. A click sends the decision to the
# API, waits a moment, and reruns the page to show the new state.
if case["awaiting_decision"]:
    st.divider()
    st.markdown("**Your decision**")
    note = st.text_input("Note (required for more work)")
    col1, col2, col3 = st.columns(3)
    for column, action, label in (
        (col1, "escalate", "Escalate"),
        (col2, "close", "Close"),
        (col3, "more_work", "Send back for more work"),
    ):
        if column.button(label):
            body = {"action": action, "note": note or None, "decided_by": "investigator"}
            httpx.post(f"{API_URL}/cases/{case_id}/decision", json=body, timeout=10)
            time.sleep(POLL_SECONDS)
            st.rerun()
# "Polling": while the case runs, wait a second and rerun the page to fetch fresh data.
elif case["status"] == "running":
    time.sleep(POLL_SECONDS)
    st.rerun()
