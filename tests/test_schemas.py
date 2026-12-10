import pytest
from pydantic import ValidationError

from copilot.schemas import Claim, EvidenceRef, FindingDraft, LedgerEntry, Typology


def test_claim_must_cite_at_least_one_ledger_entry():
    with pytest.raises(ValidationError):
        Claim(text="Funds moved quickly.", ledger_ids=[])


def test_finding_needs_evidence():
    with pytest.raises(ValidationError):
        FindingDraft(claim="Something happened.", evidence=[])


def test_ledger_ids_follow_the_agent_prefix_pattern():
    evidence = [EvidenceRef(kind="transaction", ref="42")]
    LedgerEntry(
        id="TXN-01", agent="transaction_analyst", round=1, claim="Valid.", evidence=evidence
    )
    with pytest.raises(ValidationError):
        LedgerEntry(
            id="X-1", agent="transaction_analyst", round=1, claim="Bad ID.", evidence=evidence
        )


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("FAN-OUT", Typology.FAN_OUT),
        ("Scatter-Gather", Typology.SCATTER_GATHER),
        ("GATHER-SCATTER", Typology.GATHER_SCATTER),
        ("cycle", Typology.CYCLE),
        ("something else", Typology.NONE),
    ],
)
def test_typology_from_label(label, expected):
    assert Typology.from_label(label) is expected
