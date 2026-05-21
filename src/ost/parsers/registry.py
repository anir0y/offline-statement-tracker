from __future__ import annotations

import re
from typing import Callable

from .base import Parser

# Order matters: more specific (CARD) patterns must come before generic (BANK) for the same brand.
DETECTORS: list[tuple[str, list[re.Pattern]]] = [
    ("HDFC_CARD", [re.compile(r"HDFC.*Credit\s+Card", re.I), re.compile(r"HDFC\s+Bank\s+Credit\s+Card", re.I)]),
    ("AXIS_CARD", [re.compile(r"Axis\s+Bank.*Credit\s+Card", re.I), re.compile(r"AXIS\s+CC", re.I)]),
    ("ICICI_CARD", [re.compile(r"ICICI.*Credit\s+Card", re.I)]),
    ("SBI_CARD", [re.compile(r"SBI\s*Card(?!\s*Holder)", re.I)]),
    ("HDFC_BANK", [re.compile(r"HDFC\s+BANK", re.I)]),
    ("ICICI_BANK", [re.compile(r"ICICI\s+BANK", re.I)]),
    ("SBI_BANK", [re.compile(r"State\s+Bank\s+of\s+India|\bSBIN\b", re.I)]),
    ("AXIS_BANK", [re.compile(r"AXIS\s+BANK", re.I)]),
    ("KOTAK_BANK", [re.compile(r"KOTAK\s+MAHINDRA", re.I), re.compile(r"\bKOTAK\b", re.I)]),
]

# "Card ending 1234" / "Card no. XXXXXXXXXXXX1234" / "Card number ending in 1234"
CARD_END_RX = re.compile(
    r"Card\s+(?:no\.?|number|ending)?\s*[:#]?\s*(?:XXXX[\s-]*)*(?:ending(?:\s+in)?\s*[-:]?\s*)?(\d{4})\b",
    re.I,
)
# "A/c No: 50100123456789" / "Account Number: 001234567890" / "A/C XXXXXX1234"
ACCOUNT_RX = re.compile(
    r"(?:A/?c|Account)\s*(?:No\.?|Number)?\s*[:#]?\s*([X*\d]{6,})",
    re.I,
)


def detect_bank(text: str) -> tuple[str, str | None]:
    """Return (bank_code, last4_or_none) from raw statement text."""
    bank = "GENERIC"
    for code, patterns in DETECTORS:
        if any(p.search(text) for p in patterns):
            bank = code
            break

    last4: str | None = None
    if "CARD" in bank:
        m = CARD_END_RX.search(text)
        if m:
            last4 = m.group(1)
    if not last4:
        m = ACCOUNT_RX.search(text)
        if m:
            digits = re.sub(r"\D", "", m.group(1))
            if len(digits) >= 4:
                last4 = digits[-4:]
    return bank, last4


# --- Parser registry ---------------------------------------------------------

PARSERS: dict[str, Callable[[], Parser]] = {}


def register(code: str):
    def deco(cls):
        PARSERS[code] = cls
        cls.bank_code = code
        return cls
    return deco


def get_parser(code: str) -> Parser:
    if code in PARSERS:
        return PARSERS[code]()
    from .generic_llm import GenericLLMParser  # noqa: PLC0415
    return GenericLLMParser()


def autoload_parsers() -> None:
    """Import all concrete parser modules so their @register hooks fire."""
    from . import (  # noqa: F401, PLC0415
        axis_bank,
        axis_card,
        generic_llm,
        hdfc_bank,
        hdfc_card,
        icici_bank,
        kotak_bank,
        sbi_bank,
    )
