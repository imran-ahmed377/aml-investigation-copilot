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

TS_FORMAT = "%Y/%m/%d %H:%M"
_BEGIN = re.compile(r"^BEGIN LAUNDERING ATTEMPT - ([A-Z][A-Z \-]*?)\s*(?::\s*(.*))?$")
_END = re.compile(r"^END LAUNDERING ATTEMPT")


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


@dataclass
class Attempt:
    attempt_id: int
    typology: Typology
    description: str
    rows: list[TxnRow] = field(default_factory=list)


def account_key(bank: str, account: str) -> str:
    """'<bank id>-<account number>': account numbers are only unique within a bank."""
    return f"{bank.strip()}-{account.strip()}"


def parse_ts(value: str) -> datetime:
    return datetime.strptime(value.strip(), TS_FORMAT)


def parse_txn_row(fields: Sequence[str]) -> TxnRow:
    if len(fields) < 10:
        raise ValueError(f"Expected at least 10 fields, got {len(fields)}: {fields}")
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
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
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
