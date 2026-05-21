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

# SBI columns: Txn Date | Value Date | Description | Ref No./Cheque No. | Debit | Credit | Balance
# Two leading dates, then narration + ref + 2 or 3 trailing numeric tokens.
TXN_RX = re.compile(
    r"^(?P<txn_date>\d{2}\s\w{3}\s\d{4}|\d{2}[/-]\d{2}[/-]\d{2,4})\s+"
    r"(?P<value_date>\d{2}\s\w{3}\s\d{4}|\d{2}[/-]\d{2}[/-]\d{2,4})\s+"
    r"(?P<body>.+?)\s+(?P<amounts>[\d.,\s]+)$"
)


@register("SBI_BANK")
class SBIBankParser(Parser):
    bank_code = "SBI_BANK"

    def parse(self, pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]:
        out: list[Transaction] = []
        acct_id = account.id if account else "unknown_SBI_BANK"
        for line in split_lines(pages):
            m = TXN_RX.match(line)
            if not m:
                continue
            d = parse_date(m.group("txn_date"))
            if not d:
                continue
            body = m.group("body").strip()
            money = find_money_tokens(m.group("amounts"))
            if not money:
                continue

            # SBI may show "0.00" placeholders. Last value is always balance.
            balance = money[-1]
            non_balance = money[:-1]
            debit = next((x for x in non_balance if x > 0), None)

            credit = is_credit_by_cues(body)
            # If two non-balance tokens (debit, credit), first nonzero wins.
            if len(non_balance) == 2:
                if non_balance[0] > 0 and non_balance[1] == 0:
                    credit = False
                elif non_balance[0] == 0 and non_balance[1] > 0:
                    credit = True
                debit = non_balance[0] if non_balance[0] > 0 else non_balance[1]
            elif len(non_balance) == 1:
                debit = non_balance[0]

            if debit is None:
                continue
            amount = debit if credit else -debit

            out.append(Transaction.from_fields(
                account_id=acct_id,
                txn_date=d,
                posted_date=parse_date(m.group("value_date")),
                amount=amount,
                description=body,
                reference=extract_reference(body),
                utr=extract_utr(body),
                balance_after=balance,
                raw_row={"line": line},
                source_file=source_file,
            ))
        return out
