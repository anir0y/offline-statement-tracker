from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

UTR_RX = re.compile(r"UTR[:\s/\-]*([A-Z0-9]{10,22})", re.I)
ALT_UTR_RX = re.compile(r"\b(?:RRN|REF|UTRN)[:\s/\-]*([A-Z0-9]{10,22})", re.I)

CREDIT_CUES = (
    "CR-", " CR ", "CREDIT", "DEPOSIT", "REFUND", "INT.PD", "INTEREST PD",
    "REVERSAL", "SAL ", "SALARY", "RECEIVED", "BY TRF", "BY-TRF",
)


def extract_utr(text: str) -> str | None:
    m = UTR_RX.search(text) or ALT_UTR_RX.search(text)
    if m:
        return m.group(1).upper()
    return None


def parse_amount(raw: str) -> Decimal:
    """Parse Indian-format numbers like '1,23,456.78' or '12,345.00'."""
    cleaned = re.sub(r"[^\d.\-]", "", raw)
    if not cleaned or cleaned in ("-", "."):
        return Decimal("0")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return Decimal("0")


DATE_FORMATS = (
    "%d/%m/%y", "%d/%m/%Y",
    "%d-%m-%y", "%d-%m-%Y",
    "%d %b %Y", "%d %b %y",
    "%d %B %Y", "%d %B %y",
    "%Y-%m-%d",
    "%d.%m.%y", "%d.%m.%Y",
)


def parse_date(raw: str) -> date | None:
    raw = (raw or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def split_lines(pages: list[str]) -> list[str]:
    """Flatten pages to clean non-empty lines, stripping form-feeds."""
    out: list[str] = []
    for p in pages:
        for line in p.splitlines():
            s = line.rstrip()
            if s:
                out.append(s)
    return out


def is_credit_by_cues(body: str) -> bool:
    return any(c in body.upper() for c in CREDIT_CUES)


_AMOUNT_TOKEN_RX = re.compile(r"[\d,]+\.\d{2}")


def find_money_tokens(s: str) -> list[Decimal]:
    return [parse_amount(t) for t in _AMOUNT_TOKEN_RX.findall(s)]


# Pull "UPI/123456", "IMPS/9988", "NEFT/N123...", "N123456789012",
# "ATW/0001234", or generic ALPHA-NUMERIC ref tokens out of a narration.
REF_TOKEN_RX = re.compile(
    r"\b("
    r"UPI/[A-Z0-9]+|IMPS/[A-Z0-9]+|NEFT/[A-Z0-9]+|RTGS/[A-Z0-9]+|"
    r"ATW/\d+|"
    r"[A-Z]{2,5}\d{8,}|"
    r"N\d{12,}"
    r")\b",
    re.I,
)


def extract_reference(text: str) -> str | None:
    m = REF_TOKEN_RX.search(text)
    return m.group(1) if m else None
