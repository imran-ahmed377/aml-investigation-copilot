import random
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from copilot.data.guidance import chunk_html
from copilot.data.ibm import account_key, parse_patterns, parse_txn_row
from copilot.data.synthetic import make_profile, near_miss
from copilot.data.vectors import vector_literal
from copilot.schemas import Typology

# Small sample files in the same format as the real data, stored in tests/fixtures/.
FIXTURES = Path(__file__).parent / "fixtures"


# One real-looking CSV row (a self-transfer: the same account on both sides) turned into a
# TxnRow. The last column "0" means "not laundering".
def test_parse_txn_row():
    fields = (
        "2022/09/01 00:20,10,8000EBD30,10,8000EBD30,"
        "3697.34,US Dollar,3697.34,US Dollar,Reinvestment,0"
    )
    row = parse_txn_row(fields.split(","))
    assert row.ts == datetime(2022, 9, 1, 0, 20)
    assert row.from_account == "10-8000EBD30" == row.to_account
    assert row.amount_paid == Decimal("3697.34")
    assert row.payment_format == "Reinvestment"
    assert row.is_laundering is False


def test_account_key_strips_whitespace():
    assert account_key(" 012 ", "80011F990 ") == "012-80011F990"


# The sample pattern file holds three attempts: fan-out (2 rows), cycle (3) and stack (1).
def test_parse_patterns_groups_attempts_with_their_typology():
    lines = (FIXTURES / "HI-Small_Patterns_sample.txt").read_text().splitlines()
    attempts = parse_patterns(lines)
    assert [a.typology for a in attempts] == [Typology.FAN_OUT, Typology.CYCLE, Typology.STACK]
    assert [len(a.rows) for a in attempts] == [2, 3, 1]
    assert attempts[0].description == "Max 16-degree Fan-Out"
    assert attempts[1].rows[0].payment_currency == "US Dollar"


# The sample HTML page has traps on purpose: a nested list item, a too-short item, and a menu
# outside <main>. None of them may become a separate chunk.
def test_chunk_html_one_chunk_per_indicator():
    html = (FIXTURES / "fintrac_sample.html").read_text()
    chunks = chunk_html(html, "https://example.test/page")
    texts = [c.text for c in chunks]
    assert chunks[0].title == "Sample indicators for financial entities"
    assert texts[0].startswith("Funds are deposited")
    assert chunks[0].section == "Indicators related to transactions"
    assert any("nested detail" in t for t in texts), "nested items stay with their parent"
    assert not any(t == "A nested detail that belongs to the item above." for t in texts)
    assert "Too short." not in texts
    assert "Home" not in texts, "navigation outside <main> is ignored"
    assert chunks[-1].section == "Indicators related to the client"
    assert len({c.chunk_id for c in chunks}) == len(chunks)


# The variant must differ from the name by at most one letter in length.
def test_near_miss_is_close_but_different():
    rng = random.Random(1)
    for name in ["Jonathan Mbeki", "Ana Li", "Siobhan O'Connor"]:
        variant = near_miss(name, rng)
        assert variant != name
        assert abs(len(variant) - len(name)) <= 1


# With mismatch=True the declared volume is at most 20% of the observed 100,000.
def test_mismatched_profile_declares_far_less_than_observed():
    rng = random.Random(3)
    profile = make_profile("Ana Li", "1-A", 100_000.0, rng, mismatch=True)
    assert profile["expected_monthly_volume"] <= 20_000


def test_vector_literal():
    assert vector_literal([0.5, 1]) == "[0.500000,1.000000]"
