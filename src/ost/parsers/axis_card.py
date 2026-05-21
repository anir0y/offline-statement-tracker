from __future__ import annotations

import re

from ..models import Account, Transaction
from ._common import extract_reference, extract_utr, parse_amount, parse_date, split_lines
from .base import Parser
from .registry import register

# Axis CC row: "05/12/2024 06/12/2024 ZOMATO MEDIA PVT LTD 250.00 Dr"
# or credit:    "20/12/2024 21/12/2024 PAYMENT RECEIVED 5,000.00 Cr"
TXN_RX = re.compile(
    r"^(?P<txn_date>\d{2}[/-]\d{2}[/-]\d{2,4})\s+"
    r"(?P<posted_date>\d{2}[/-]\d{2}[/-]\d{2,4})\s+"
    r"(?P<body>.+?)\s+"
    r"(?P<amount>[\d.,]+\.\d{2})\s+"
    r"(?P<flag>Dr|Cr)\s*$",
    re.I,
)


@register("AXIS_CARD")
class AxisCardParser(Parser):
    bank_code = "AXIS_CARD"

    def parse(self, pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]:
        out: list[Transaction] = []
        acct_id = account.id if account else "unknown_AXIS_CARD"
        for line in split_lines(pages):
            m = TXN_RX.match(line)
            if not m:
                continue
            d = parse_date(m.group("txn_date"))
            if not d:
                continue
            body = m.group("body").strip()
            amt = parse_amount(m.group("amount"))
            if amt == 0:
                continue
            credit = m.group("flag").upper() == "CR"
            signed = amt if credit else -amt

            out.append(Transaction.from_fields(
                account_id=acct_id,
                txn_date=d,
                posted_date=parse_date(m.group("posted_date")),
                amount=signed,
                description=body,
                reference=extract_reference(body),
                utr=extract_utr(body),
                raw_row={"line": line, "flag": m.group("flag")},
                source_file=source_file,
            ))
        return out
