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

# Axis Bank format: Tran Date | Chq No | Particulars | Debit | Credit | Balance
# Typical PDF text: "05/12/2024 - SOME PARTICULARS UTR... 250.00 0.00 45,750.00"
# or with credit: "07/12/2024 - SALARY CR 0.00 50,000.00 95,750.00"
TXN_RX = re.compile(
    r"^(?P<date>\d{2}[/-]\d{2}[/-]\d{2,4})\s+(?P<body>.+?)\s+(?P<amounts>[\d.,]+\s+[\d.,]+\s+[\d.,]+)$"
)


@register("AXIS_BANK")
class AxisBankParser(Parser):
    bank_code = "AXIS_BANK"

    def parse(self, pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]:
        out: list[Transaction] = []
        acct_id = account.id if account else "unknown_AXIS_BANK"
        for line in split_lines(pages):
            m = TXN_RX.match(line)
            if not m:
                continue
            d = parse_date(m.group("date"))
            if not d:
                continue
            body = m.group("body").strip()
            money = find_money_tokens(m.group("amounts"))
            if len(money) != 3:
                continue
            debit, credit_amt, balance = money

            if credit_amt > 0 and debit == 0:
                amount = credit_amt
            elif debit > 0 and credit_amt == 0:
                amount = -debit
            else:
                # Both 0 or both populated: lean on cues.
                amt = max(debit, credit_amt)
                amount = amt if is_credit_by_cues(body) else -amt

            out.append(Transaction.from_fields(
                account_id=acct_id,
                txn_date=d,
                amount=amount,
                description=body,
                reference=extract_reference(body),
                utr=extract_utr(body),
                balance_after=balance,
                raw_row={"line": line},
                source_file=source_file,
            ))
        return out
