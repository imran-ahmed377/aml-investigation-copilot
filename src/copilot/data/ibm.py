"""Parsing for the IBM "Transactions for Anti-Money Laundering" files.

Transaction CSV columns, by position (the two account columns share a header):
    Timestamp, From Bank, Account, To Bank, Account, Amount Received,
    Receiving Currency, Amount Paid, Payment Currency, Payment Format, Is Laundering

The pattern file groups laundering transactions into attempts:
    BEGIN LAUNDERING ATTEMPT - FAN-OUT:  Max 16-degree Fan-Out
    2022/09/01 00:06,021174,800737690,012,80011F990,2848.96,Euro,2848.96,Euro,ACH,1
    ...
    END LAUNDERING ATTEMPT - FAN-OUT

Check both against the files you download; adjust here if the format differs.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from copilot.schemas import Typology

# Timestamps in the files look like "2022/09/01 00:06".
TS_FORMAT = "%Y/%m/%d %H:%M"

# Normal activity in HI-Small stops at the end of 10 September 2022. The generator then lets the
# open laundering attempts finish, so from 11 to 18 September there are only a few hundred rows
# a day, mostly laundering. Loading those days would let a date alone give the answer away, so
# the loader leaves out everything from this moment on (docs/adr/0006-no-leaks-through-dates.md).
NORMAL_DATA_ENDS = datetime(2022, 9, 11)
# The two regexes find the start and end lines of a laundering attempt. The first one captures
# the pattern name ("FAN-OUT") and the description after the colon.
_BEGIN = re.compile(r"^BEGIN LAUNDERING ATTEMPT - ([A-Z][A-Z \-]*?)\s*(?::\s*(.*))?$")
_END = re.compile(r"^END LAUNDERING ATTEMPT")


# One transaction as read from the files. Amounts are Decimal, not float, so money is never
# rounded wrongly. is_laundering is None when the row has no label column.
@dataclass(frozen=True)
class TxnRow:
    ts: datetime
    from_account: str
    to_account: str
    amount_received: Decimal
    receiving_currency: str
    amount_paid: Decimal
    payment_currency: str
    payment_format: str
    is_laundering: bool | None


# One laundering attempt from the pattern file: its pattern and the transactions in it.
@dataclass
class Attempt:
    attempt_id: int
    typology: Typology
    description: str
    rows: list[TxnRow] = field(default_factory=list)


def account_key(bank: str, account: str) -> str:
    """'<bank id>-<account number>': account numbers are only unique within a bank."""
    return f"{bank.strip()}-{account.strip()}"


# Turn the text timestamp into a datetime.
def parse_ts(value: str) -> datetime:
    return datetime.strptime(value.strip(), TS_FORMAT)


# Turn one CSV row (a list of strings) into a TxnRow. The columns are read by POSITION,
# because the two account columns have the same header name.
def parse_txn_row(fields: Sequence[str]) -> TxnRow:
    if len(fields) < 10:
        raise ValueError(f"Expected at least 10 fields, got {len(fields)}: {fields}")
    # The 11th column is the label ("1" = laundering). It may be missing.
    label = fields[10].strip() if len(fields) > 10 else ""
    return TxnRow(
        ts=parse_ts(fields[0]),
        from_account=account_key(fields[1], fields[2]),
        to_account=account_key(fields[3], fields[4]),
        amount_received=Decimal(fields[5]),
        receiving_currency=fields[6].strip(),
        amount_paid=Decimal(fields[7]),
        payment_currency=fields[8].strip(),
        payment_format=fields[9].strip(),
        is_laundering=None if label == "" else label == "1",
    )


def parse_patterns(lines: Iterable[str]) -> list[Attempt]:
    """Group the pattern file's lines into laundering attempts."""
    attempts: list[Attempt] = []
    current: Attempt | None = None
    # A tiny state machine: a BEGIN line opens a new attempt, END closes it, and every row in
    # between is added to the open attempt. Rows outside any attempt are ignored.
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        # `:=` (the "walrus" operator) runs the match and saves the result in one step.
        if begin := _BEGIN.match(line):
            current = Attempt(
                attempt_id=len(attempts) + 1,
                typology=Typology.from_label(begin.group(1)),
                description=(begin.group(2) or "").strip(),
            )
            attempts.append(current)
        elif _END.match(line):
            current = None
        elif current is not None:
            current.rows.append(parse_txn_row(line.split(",")))
    return attempts
