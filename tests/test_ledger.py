from copilot.graph.ledger import add_findings, check_citations, render
from copilot.schemas import CaseReport, Claim, EvidenceRef, FindingDraft


# A small helper: a valid finding with the given claim and one piece of evidence.
def draft(text: str) -> FindingDraft:
    return FindingDraft(claim=text, evidence=[EvidenceRef(kind="transaction", ref="1")])


# Numbers keep counting across rounds: TXN-01, TXN-02, then TXN-03 in round 2.
def test_ids_continue_per_agent_across_rounds():
    first = add_findings([], "transaction_analyst", [draft("First one"), draft("Second one")], 1)
    assert [e.id for e in first] == ["TXN-01", "TXN-02"]
    second = add_findings(first, "transaction_analyst", [draft("Third one")], 2)
    assert [e.id for e in second] == ["TXN-03"]
    assert second[0].round == 2


# Two agents in the same round get different prefixes, so their IDs cannot clash.
def test_parallel_agents_never_collide():
    analyst = add_findings([], "transaction_analyst", [draft("A finding")], 1)
    screener = add_findings([], "screener", [draft("Another finding")], 1)
    assert {analyst[0].id, screener[0].id} == {"TXN-01", "SCR-01"}


# "Partly cited" has one real ID, so it is NOT uncited (but TXN-99 is still unknown).
# "Not cited at all" cites only an unknown ID, so it counts as uncited.
def test_citation_check_flags_unknown_and_uncited():
    ledger = add_findings([], "money_trail", [draft("Funds fan out.")], 1)
    report = CaseReport(
        summary=[Claim(text="Fan-out seen.", ledger_ids=["TRL-01"])],
        recommendation="escalate",
        rationale=[
            Claim(text="Partly cited.", ledger_ids=["TRL-01", "TXN-99"]),
            Claim(text="Not cited at all.", ledger_ids=["POL-07"]),
        ],
    )
    check = check_citations(report, ledger)
    assert not check.ok
    assert check.unknown_ids == ["POL-07", "TXN-99"]
    assert check.uncited_claims == ["Not cited at all."]


# A report that cites only real IDs passes.
def test_clean_report_passes():
    ledger = add_findings([], "policy", [draft("Matches an indicator.")], 1)
    report = CaseReport(
        summary=[Claim(text="Matched.", ledger_ids=["POL-01"])],
        recommendation="close",
        rationale=[Claim(text="Only one weak signal.", ledger_ids=["POL-01"])],
    )
    assert check_citations(report, ledger).ok


# The text form of the ledger used in prompts.
def test_render_is_compact_and_handles_empty():
    assert render([]) == "(empty)"
    ledger = add_findings([], "screener", [draft("No watchlist match.")], 1)
    assert render(ledger).startswith("SCR-01 [screener, medium] No watchlist match.")
