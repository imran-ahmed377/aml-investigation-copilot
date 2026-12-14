"""Deterministic stand-ins for every agent: no model, no database.

They make `make dry-run`, the tests and CI possible, and let you switch agents to
real models one at a time (REAL_AGENTS=orchestrator,transaction_analyst).
Behaviour is keyed on words in the alert's reason, so the sample alerts produce a
mix of escalations and closures. The fake writer makes one deliberate citation
mistake on its first draft, so every dry run shows the reviewer loop working.
"""

from __future__ import annotations

import random
from typing import Any

from copilot.graph.build import AgentNodes
from copilot.graph.ledger import add_findings, check_citations
from copilot.graph.state import InvestigationState, SpecialistTask
from copilot.schemas import (
    Alert,
    CaseReport,
    Claim,
    Delegation,
    EvidenceRef,
    FindingDraft,
    Lead,
    ReviewVerdict,
    Typology,
)

# A real guidance page, so the fake policy finding cites something that exists.
FINTRAC_INDICATORS_URL = (
    "https://fintrac-canafe.canada.ca/guidance-directives/transaction-operation/"
    "indicators-indicateurs/fin_mltf-eng"
)
# If the alert's reason contains one of these words, the fakes act as if the case is
# suspicious (and the report recommends escalation). Otherwise they find nothing unusual.
SUSPICIOUS_WORDS = ("fan_out", "fan_in", "cycle", "structuring", "velocity", "layering")


def _suspicious(alert: Alert) -> bool:
    return any(word in alert.reason for word in SUSPICIOUS_WORDS)


# Guess the laundering pattern from the alert's reason, e.g. "fan_out" -> Typology.FAN_OUT.
def _typology(alert: Alert) -> Typology:
    for word, typology in (
        ("fan_out", Typology.FAN_OUT),
        ("fan_in", Typology.FAN_IN),
        ("cycle", Typology.CYCLE),
    ):
        if word in alert.reason:
            return typology
    return Typology.NONE


# Make up n transaction IDs. The random generator is seeded with the alert ID, so the same
# alert always gets the same IDs: the dry run gives the same output every time.
def _txn_refs(alert: Alert, n: int) -> list[EvidenceRef]:
    rng = random.Random(alert.alert_id)
    return [
        EvidenceRef(kind="transaction", ref=str(rng.randint(100_000, 5_000_000))) for _ in range(n)
    ]


# The one-line log message every specialist adds to "events".
def _event(agent: str, entries: list) -> list[str]:
    return [f"{agent}: {len(entries)} finding(s) {', '.join(e.id for e in entries)}"]


# The fake orchestrator follows a fixed script instead of thinking:
# round 1: transaction analyst + screener; round 2: money trail + policy; then the writer.
# Open gaps from the reviewer or the human always come first.
def orchestrator(state: InvestigationState) -> dict[str, Any]:
    round_ = state.get("round", 0) + 1
    # Which specialists already have findings in the ledger. This tells us how far the script got.
    ran = {entry.agent for entry in state.get("ledger", [])}
    gaps = state.get("gaps", [])
    if gaps:
        delegations = [
            Delegation(agent="transaction_analyst", instruction="Follow up on: " + "; ".join(gaps))
        ]
        plan = "Close the open gaps before the next draft."
    elif "transaction_analyst" not in ran:
        delegations = [
            Delegation(
                agent="transaction_analyst",
                instruction="Profile the account's activity in the alert window.",
            ),
            Delegation(
                agent="screener",
                instruction="Compare activity with the customer profile and screen the name.",
            ),
        ]
        plan = "Start with the account's activity and the customer profile."
    elif "money_trail" not in ran:
        delegations = [
            Delegation(
                agent="money_trail", instruction="Follow funds from the analyst's leads, 3 hops."
            ),
            Delegation(agent="policy", instruction="Match the findings to FINTRAC indicators."),
        ]
        plan = "Follow the money and check the findings against FINTRAC indicators."
    else:
        delegations = []
        plan = "The ledger supports a recommendation."
    # Same return shape as the real orchestrator (agents/orchestrator.py).
    targets = ", ".join(d.agent for d in delegations) or "writer"
    return {
        "round": round_,
        "plan": plan,
        "pending": delegations,
        "done": not delegations,
        "gaps": [],
        "status": "running",
        "steps": 1,
        "events": [f"orchestrator (round {round_}): {plan} -> {targets}"],
    }


# Three cases: a follow-up after a review, a suspicious alert, or a normal one.
# A suspicious alert also produces two leads for the money-trail specialist.
def transaction_analyst(task: SpecialistTask) -> dict[str, Any]:
    alert = task["alert"]
    if task["instruction"].startswith("Follow up"):
        findings = [
            FindingDraft(
                claim="A second pass over the alert window confirms the earlier activity findings.",
                evidence=[EvidenceRef(kind="query", ref="get_transactions")],
                confidence="medium",
            )
        ]
        leads: list[Lead] = []
    elif _suspicious(alert):
        findings = [
            FindingDraft(
                claim=f"{alert.account_id} received funds and sent most of them out again "
                "within hours, to many counterparties.",
                evidence=_txn_refs(alert, 3),
                confidence="high",
            ),
            FindingDraft(
                claim="Outgoing payments cluster just under round amounts.",
                evidence=[EvidenceRef(kind="query", ref="summarize_activity")],
                confidence="medium",
            ),
        ]
        leads = [
            Lead(account_id=f"{alert.account_id}-cp{n}", why="Large share of outgoing funds")
            for n in (1, 2)
        ]
    else:
        findings = [
            FindingDraft(
                claim=f"Activity on {alert.account_id} follows a regular pattern with stable "
                "counterparties.",
                evidence=[EvidenceRef(kind="query", ref="get_account_profile")],
                confidence="low",
            )
        ]
        leads = []
    # Like the real specialists, the fakes send their findings through the ledger to get IDs.
    entries = add_findings(task["ledger"], "transaction_analyst", findings, task["round"])
    return {
        "ledger": entries,
        "leads": leads,
        "steps": 1,
        "events": _event("transaction_analyst", entries),
    }


# Reports a pattern if the reason names one, a vaguer trail if the alert is suspicious,
# and a stable set of counterparties otherwise.
def money_trail(task: SpecialistTask) -> dict[str, Any]:
    alert = task["alert"]
    typology = _typology(alert)
    if typology is not Typology.NONE:
        claim = f"Funds from {alert.account_id} move in a {typology.value} pattern over 2 hops."
        findings = [FindingDraft(claim=claim, evidence=_txn_refs(alert, 2), confidence="high")]
    elif _suspicious(alert):
        claim = "Funds pass through 2 hops to accounts with no other activity."
        findings = [FindingDraft(claim=claim, evidence=_txn_refs(alert, 2), confidence="medium")]
    else:
        claim = "Funds go to a small, stable set of counterparties."
        findings = [
            FindingDraft(
                claim=claim,
                evidence=[EvidenceRef(kind="query", ref="get_counterparties")],
                confidence="low",
            )
        ]
    entries = add_findings(task["ledger"], "money_trail", findings, task["round"])
    return {
        "ledger": entries,
        "typology": typology,
        "steps": 1,
        "events": _event("money_trail", entries),
    }


# The screener never finds a name match; for suspicious alerts it also flags that activity
# does not fit the customer's profile. insert(0, ...) puts that finding first.
def screener(task: SpecialistTask) -> dict[str, Any]:
    alert = task["alert"]
    findings = [
        FindingDraft(
            claim="No watchlist name matches the customer at a score of 85 or more.",
            evidence=[EvidenceRef(kind="watchlist", ref="screen_name")],
            confidence="low",
        )
    ]
    if _suspicious(alert):
        findings.insert(
            0,
            FindingDraft(
                claim="Monthly activity is about six times the volume declared at onboarding.",
                evidence=[EvidenceRef(kind="profile", ref=alert.account_id)],
                confidence="medium",
            ),
        )
    entries = add_findings(task["ledger"], "screener", findings, task["round"])
    return {"ledger": entries, "steps": 1, "events": _event("screener", entries)}


# One finding that links (or does not link) the case to FINTRAC's indicators.
def policy(task: SpecialistTask) -> dict[str, Any]:
    if _suspicious(task["alert"]):
        claim = "The findings match FINTRAC indicators for rapid movement of funds."
        confidence = "medium"
    else:
        claim = "No FINTRAC indicator matches the findings."
        confidence = "low"
    findings = [
        FindingDraft(
            claim=claim,
            evidence=[EvidenceRef(kind="guidance", ref=FINTRAC_INDICATORS_URL)],
            confidence=confidence,
        )
    ]
    entries = add_findings(task["ledger"], "policy", findings, task["round"])
    return {"ledger": entries, "steps": 1, "events": _event("policy", entries)}


# Builds a report from the ledger: high-confidence findings become red flags, and any red
# flag means "escalate".
def writer(state: InvestigationState) -> dict[str, Any]:
    ledger = state.get("ledger", [])
    alert = state["alert"]
    high = [entry for entry in ledger if entry.confidence == "high"]
    first_id = ledger[0].id if ledger else "NONE"
    rationale_ids = [entry.id for entry in (high or ledger[:2])] or [first_id]
    # On the FIRST draft only, cite "TXN-99", an ID that does not exist. The reviewer catches it
    # and sends the draft back, so every dry run shows the review loop. The second draft is clean.
    if state.get("review_rounds", 0) == 0:
        rationale_ids = [*rationale_ids, "TXN-99"]  # deliberate mistake: shows the reviewer loop
    report = CaseReport(
        summary=[
            Claim(
                text=f"Alert {alert.alert_id} on {alert.account_id} was investigated "
                f"in {state.get('round', 1)} rounds.",
                ledger_ids=[first_id],
            )
        ],
        red_flags=[Claim(text=entry.claim, ledger_ids=[entry.id]) for entry in high],
        typology=state.get("typology", Typology.NONE),
        recommendation="escalate" if high else "close",
        rationale=[
            Claim(
                text="Independent findings point to layering."
                if high
                else "The activity has a regular, plausible explanation.",
                ledger_ids=rationale_ids,
            )
        ],
    )
    return {
        "draft": report,
        "steps": 1,
        "events": [f"writer: draft recommends {report.recommendation}"],
    }


# Only the mechanical citation check. The real reviewer also asks a model about support.
def reviewer(state: InvestigationState) -> dict[str, Any]:
    check = check_citations(state["draft"], state.get("ledger", []))
    rounds = state.get("review_rounds", 0) + 1
    if check.ok:
        verdict = ReviewVerdict(passed=True)
        event = f"reviewer (round {rounds}): passed"
    else:
        verdict = ReviewVerdict(
            passed=False,
            unknown_ledger_ids=check.unknown_ids,
            uncited_claims=check.uncited_claims,
            gaps=[f"Fix citations: {', '.join(check.unknown_ids)} not in the ledger"],
        )
        event = f"reviewer (round {rounds}): sent back, unknown IDs {check.unknown_ids}"
    return {
        "review": verdict,
        "review_rounds": rounds,
        "gaps": verdict.gaps,
        "steps": 1,
        "events": [event],
    }


# All seven fakes in one AgentNodes, ready to pass to build_graph().
def fake_nodes() -> AgentNodes:
    return AgentNodes(
        orchestrator=orchestrator,
        transaction_analyst=transaction_analyst,
        money_trail=money_trail,
        screener=screener,
        policy=policy,
        writer=writer,
        reviewer=reviewer,
    )
