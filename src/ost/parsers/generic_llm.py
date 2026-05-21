from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Callable

from ..models import Account, Transaction
from ._common import extract_reference, extract_utr, parse_amount, parse_date
from .base import Parser
from .registry import register

PROMPT_PATH = Path(__file__).parent / "prompts" / "generic_extraction.txt"


def _load_prompt(text: str) -> str:
    template = PROMPT_PATH.read_text()
    return template.replace("{STATEMENT_TEXT}", text)


@register("GENERIC")
class GenericLLMParser(Parser):
    """Last-resort parser that asks the configured LLM to convert raw text into rows."""

    bank_code = "GENERIC"

    def __init__(self, *, extractor: Callable[[str], list[dict]] | None = None):
        # Dependency injection makes the parser easy to test without a real LLM.
        self._extractor = extractor

    def _default_extractor(self, text: str) -> list[dict]:
        from ..llm.factory import get_provider  # noqa: PLC0415
        provider = get_provider()
        return provider.extract_transactions(text)

    def parse(self, pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]:
        text = "\n".join(pages)
        extract = self._extractor or self._default_extractor
        rows = extract(text) or []
        out: list[Transaction] = []
        acct_id = account.id if account else "unknown_GENERIC"

        for row in rows:
            d = self._coerce_date(row.get("date"))
            if d is None:
                continue
            amt_raw = row.get("amount")
            try:
                amt = parse_amount(str(amt_raw)) if amt_raw is not None else Decimal("0")
            except Exception:
                continue
            if amt == 0:
                continue
            direction = (row.get("direction") or "").lower()
            signed = amt if direction == "credit" else -amt
            description = str(row.get("description") or "").strip()
            if not description:
                continue

            balance = row.get("balance")
            balance_dec: Decimal | None
            try:
                balance_dec = parse_amount(str(balance)) if balance not in (None, "") else None
            except Exception:
                balance_dec = None

            out.append(Transaction.from_fields(
                account_id=acct_id,
                txn_date=d,
                amount=signed,
                description=description,
                reference=row.get("reference") or extract_reference(description),
                utr=extract_utr(description),
                balance_after=balance_dec,
                raw_row=row,
                source_file=source_file,
            ))
        return out

    @staticmethod
    def _coerce_date(value) -> date | None:
        if not value:
            return None
        if isinstance(value, date):
            return value
        return parse_date(str(value))
