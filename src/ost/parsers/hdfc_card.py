from __future__ import annotations

import re

from ..models import Account, Transaction
from ._common import (
    extract_reference,
    extract_utr,
    parse_amount,
    parse_date,
    split_lines,
)
from .base import Parser
from .registry import register

# HDFC CC row: "05/12/2024 ZOMATO MEDIA PVT LTD BANGALORE IN 250.00"
# Credit (refund/payment) is marked with " Cr" suffix:
#   "20/12/2024 PAYMENT RECEIVED THANK YOU 5,000.00 Cr"
TXN_RX = re.compile(
    r"^(?P<date>\d{2}[/-]\d{2}[/-]\d{2,4})\s+(?P<body>.+?)\s+(?P<amount>[\d.,]+(?:\.\d{2}))(?P<cr>\s*Cr)?\s*$",
    re.I,
)


@register("HDFC_CARD")
class HDFCCardParser(Parser):
    bank_code = "HDFC_CARD"

    def parse(self, pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]:
        out: list[Transaction] = []
        acct_id = account.id if account else "unknown_HDFC_CARD"
        for line in split_lines(pages):
            m = TXN_RX.match(line)
            if not m:
                continue
            d = parse_date(m.group("date"))
            if not d:
                continue
            body = m.group("body").strip()
            # Skip header-ish rows ("Transaction Description", etc.)
            if not re.search(r"[A-Za-z]{3,}", body):
                continue
            amt = parse_amount(m.group("amount"))
            if amt == 0:
                continue
            credit = bool(m.group("cr"))
            # On credit-card statements, a charge is a debit (negative on the cash equivalent of spend).
            signed = amt if credit else -amt

            out.append(Transaction.from_fields(
                account_id=acct_id,
                txn_date=d,
                amount=signed,
                description=body,
                reference=extract_reference(body),
                utr=extract_utr(body),
                raw_row={"line": line, "cr": credit},
                source_file=source_file,
            ))
        return out
