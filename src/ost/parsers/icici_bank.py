from __future__ import annotations

import re
from decimal import Decimal

from ..models import Account, Transaction
from ._common import (
    extract_reference,
    extract_utr,
    find_money_tokens,
    is_credit_by_cues,
    parse_date,
    split_lines,
)
from .base import Parser
from .registry import register

# ICICI rows look like:
#   05-12-2024 BIL/001234567/ZOMATO ORDER/UTR12345 DR 250.00 50,000.00
# or
#   07-12-2024 NEFT-COMPANY PVT LTD-SALARY DEC CR 50,000.00 1,00,000.00
TXN_RX = re.compile(
    r"^(?P<date>\d{2}[-/]\d{2}[-/]\d{2,4})\s+(?P<body>.+?)\s+(?P<flag>DR|CR|Dr|Cr)\s+(?P<amounts>[\d.,\s]+)$"
)


@register("ICICI_BANK")
class ICICIBankParser(Parser):
    bank_code = "ICICI_BANK"

    def parse(self, pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]:
        out: list[Transaction] = []
        acct_id = account.id if account else "unknown_ICICI_BANK"
        for line in split_lines(pages):
            m = TXN_RX.match(line)
            if not m:
                continue
            d = parse_date(m.group("date"))
            if not d:
                continue
            body = m.group("body").strip()
            flag = m.group("flag").upper()
            money = find_money_tokens(m.group("amounts"))
            if not money:
                continue
            amount = money[0]
            balance = money[1] if len(money) > 1 else None
            signed = amount if flag == "CR" else -amount

            out.append(Transaction.from_fields(
                account_id=acct_id,
                txn_date=d,
                amount=signed,
                description=body,
                reference=extract_reference(body),
                utr=extract_utr(body),
                balance_after=balance,
                raw_row={"line": line, "flag": flag},
                source_file=source_file,
            ))
        return out
