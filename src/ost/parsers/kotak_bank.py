from __future__ import annotations

import re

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

# Kotak: Date | Narration | Chq/Ref No | Withdrawal(Dr) | Deposit(Cr) | Balance
# In PDFs the Dr/Cr suffix is appended to the amount, e.g. "250.00(Dr)" or "50,000.00(Cr)".
TXN_RX = re.compile(
    r"^(?P<date>\d{2}[-/]\d{2}[-/]\d{2,4})\s+(?P<body>.+?)\s+(?P<amount>[\d.,]+)\s*\((?P<flag>Dr|Cr)\)\s+(?P<balance>[\d.,]+)$",
    re.I,
)


@register("KOTAK_BANK")
class KotakBankParser(Parser):
    bank_code = "KOTAK_BANK"

    def parse(self, pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]:
        out: list[Transaction] = []
        acct_id = account.id if account else "unknown_KOTAK_BANK"
        for line in split_lines(pages):
            m = TXN_RX.match(line)
            if not m:
                continue
            d = parse_date(m.group("date"))
            if not d:
                continue
            body = m.group("body").strip()
            amt = find_money_tokens(m.group("amount"))
            balance = find_money_tokens(m.group("balance"))
            if not amt or not balance:
                continue
            signed = amt[0] if m.group("flag").upper() == "CR" else -amt[0]

            out.append(Transaction.from_fields(
                account_id=acct_id,
                txn_date=d,
                amount=signed,
                description=body,
                reference=extract_reference(body),
                utr=extract_utr(body),
                balance_after=balance[0],
                raw_row={"line": line},
                source_file=source_file,
            ))
        return out
