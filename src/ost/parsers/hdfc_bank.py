from __future__ import annotations

import re
from decimal import Decimal

from ..models import Account, Transaction
from ._common import (
    extract_reference,
    extract_utr,
    find_money_tokens,
    is_credit_by_cues,
    parse_amount,
    parse_date,
    split_lines,
)
from .base import Parser
from .registry import register

# A line looks like:
#  05/12/24 UPI-... UPI/123 05/12/24 250.00 87,251.00
# or with deposit:
#  07/12/24 NEFT CR-... N123 07/12/24 50,000.00 95,750.00
# We anchor on the leading date, capture narration greedily, then read the
# trailing numeric tokens. The trailing tokens are 2 (withdrawal+balance OR
# deposit+balance) or 3 (withdrawal + deposit + balance).
TXN_RX = re.compile(
    r"^(?P<date>\d{2}[/-]\d{2}[/-]\d{2,4})\s+(?P<body>.+?)\s+(?P<value_date>\d{2}[/-]\d{2}[/-]\d{2,4})\s+(?P<amounts>[\d.,\s]+)$"
)


def _parse_trailing_amounts(raw: str) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Return (withdrawal, deposit, balance).

    The trailing block has 2 or 3 numeric tokens. We greedily split by 2+ spaces;
    if only 2 tokens, we don't know withdrawal vs deposit. Caller must use context
    (e.g. "CR-" narration → deposit).
    """
    tokens = [t for t in re.split(r"\s{2,}|\s(?=[\d])", raw.strip()) if t]
    # Fallback: split on whitespace and only keep numeric-looking tokens.
    if len(tokens) > 3 or len(tokens) < 2:
        tokens = re.findall(r"[\d,]+\.\d{2}", raw)
    decs = [parse_amount(t) for t in tokens if re.search(r"\d", t)]
    if len(decs) == 3:
        return decs[0], decs[1], decs[2]
    if len(decs) == 2:
        return decs[0], None, decs[1]
    if len(decs) == 1:
        return None, None, decs[0]
    return None, None, None


CREDIT_CUES = ("CR-", " CR ", "CREDIT", "DEPOSIT", "REFUND", "INT.PD", "INTEREST PD", "REVERSAL", "SAL ", "SALARY")


def _is_credit(body: str, *, withdrawal: Decimal | None, deposit: Decimal | None) -> bool:
    upper = body.upper()
    if any(c in upper for c in CREDIT_CUES):
        return True
    if deposit and not withdrawal:
        return True
    return False


@register("HDFC_BANK")
class HDFCBankParser(Parser):
    bank_code = "HDFC_BANK"

    def parse(self, pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]:
        lines = split_lines(pages)
        out: list[Transaction] = []
        acct_id = account.id if account else "unknown_HDFC_BANK"

        for raw_line in lines:
            m = TXN_RX.match(raw_line)
            if not m:
                continue
            d = parse_date(m.group("date"))
            if not d:
                continue
            body = m.group("body").strip()
            wd, dep, bal = _parse_trailing_amounts(m.group("amounts"))
            if wd is None and dep is None and bal is None:
                continue

            credit = _is_credit(body, withdrawal=wd, deposit=dep)
            mag = dep if credit and dep is not None else (wd if wd is not None else (dep or Decimal("0")))
            if mag is None:
                continue
            amount = mag if credit else -mag
            if amount == 0:
                continue

            # Reference: chq/ref token like "UPI/123" or "N123..." inside body.
            ref_match = re.search(r"\b([A-Z]{2,5}\d{6,}|UPI/\d+|IMPS/\d+|NEFT/\d+|ATW/\d+|N\d{12,})\b", body)
            reference = ref_match.group(1) if ref_match else None

            txn = Transaction.from_fields(
                account_id=acct_id,
                txn_date=d,
                posted_date=parse_date(m.group("value_date")),
                amount=amount,
                description=body,
                reference=reference,
                utr=extract_utr(body),
                balance_after=bal,
                raw_row={"line": raw_line, "amounts": m.group("amounts")},
                source_file=source_file,
            )
            out.append(txn)
        return out
