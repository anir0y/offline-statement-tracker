"""Spend analytics. Returns plain Python structures so the module has no hard
dependency on pandas (the Streamlit layer can wrap results in DataFrames).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Iterable

from .models import Transaction


@dataclass
class MonthlySpend:
    month: str  # "YYYY-MM"
    debit_total: Decimal = Decimal("0")
    credit_total: Decimal = Decimal("0")

    @property
    def net(self) -> Decimal:
        return self.credit_total + self.debit_total


@dataclass
class CategoryBreakdown:
    category: str
    total: Decimal
    pct: float


@dataclass
class MerchantStat:
    merchant: str
    total: Decimal
    txn_count: int


@dataclass
class RecurringCharge:
    merchant: str
    monthly_amount: Decimal
    months_seen: int
    last_seen: date


def _eligible(txns: Iterable[Transaction]) -> list[Transaction]:
    """Exclude duplicates (UTR/self-transfer) and pure-internal transfers."""
    return [t for t in txns if not t.is_duplicate and t.dedup_reason != "internal_transfer"]


import re as _re

# Suffixes commonly appended by POS / UPI / NEFT narrations that aren't part
# of the merchant identity. Stripped greedily from the end during key building.
_NOISE_TOKENS = {
    "IN", "INDIA", "PVT", "LTD", "LIMITED", "P", "L", "PRIVATE", "CO",
    "BANGALORE", "MUMBAI", "DELHI", "CHENNAI", "HYDERABAD", "PUNE",
    "KOLKATA", "GURGAON", "GURUGRAM", "NOIDA", "BENGALURU",
    "ORDER", "TXN", "REF", "NO", "NUMBER", "RETAIL", "STORES",
    "ATM", "ATW", "WDL", "CASH", "BANK", "CR", "DR",
    "HDFC", "ICICI", "SBI", "AXIS", "KOTAK", "MUMBAI",
}
_ALNUM_TAIL = _re.compile(r"\s+[A-Z0-9]{5,}$")
_DIGITS_TAIL = _re.compile(r"\s+(?:ORDER|TXN|REF|NO\.?|#)?\s*\d[\d\-]*\s*$", _re.I)
_PREFIX_NOISE = ("UPI-", "IMPS-", "NEFT-", "RTGS-", "BIL-", "POS-", "PG-")
_PUNCT = set("-./*#:;,")


def _merchant_key(t: Transaction) -> str:
    raw = (t.merchant or t.description or "").strip()
    # Drop leading transit-mode prefixes like "UPI-", "IMPS-", "NEFT-"
    upper_head = raw.upper()
    for p in _PREFIX_NOISE:
        if upper_head.startswith(p):
            raw = raw[len(p):]
            break
    # Trim payee handle / utr after first slash or @
    raw = raw.split("/")[0].split("@")[0].strip()
    raw = _DIGITS_TAIL.sub("", raw).strip()
    raw = _ALNUM_TAIL.sub("", raw).strip()
    # Split on whitespace AND hyphens so "UPI-ZOMATO-UTR123" → tokens
    parts_raw = _re.split(r"[\s\-]+", raw.upper())
    parts = [p.strip(".,;:") for p in parts_raw if p.strip(".,;:")]
    # Drop pure-punctuation, numeric, or noise tokens from the end
    while parts and (
        parts[-1] in _NOISE_TOKENS
        or all(c in _PUNCT or c.isdigit() for c in parts[-1])
    ):
        parts.pop()
    # And the same from the front (e.g. "- ATM WDL" → strip leading "-")
    while parts and (
        parts[0] in _NOISE_TOKENS
        or all(c in _PUNCT or c.isdigit() for c in parts[0])
    ):
        parts.pop(0)
    cleaned = " ".join(parts).strip()
    if not cleaned or len(cleaned) < 2:
        # Last-resort fallback: original (uppercased) so it doesn't become just "-"
        cleaned = raw.upper() or "UNKNOWN"
    return cleaned[:60]


def monthly_spend(txns: list[Transaction]) -> list[MonthlySpend]:
    buckets: dict[str, MonthlySpend] = {}
    for t in _eligible(txns):
        key = f"{t.txn_date.year:04d}-{t.txn_date.month:02d}"
        m = buckets.setdefault(key, MonthlySpend(key))
        if t.amount < 0:
            m.debit_total += t.amount  # negative
        else:
            m.credit_total += t.amount
    return sorted(buckets.values(), key=lambda m: m.month)


def category_breakdown(txns: list[Transaction], *, month: str | None = None) -> list[CategoryBreakdown]:
    rows = _eligible(txns)
    if month:
        rows = [t for t in rows if f"{t.txn_date.year:04d}-{t.txn_date.month:02d}" == month]
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for t in rows:
        if t.amount >= 0:
            continue  # spend analysis only looks at debits
        totals[t.category or "Uncategorized"] += -t.amount
    grand = sum(totals.values(), start=Decimal("0"))
    if grand == 0:
        return []
    out = [CategoryBreakdown(c, v, float(v / grand) * 100.0) for c, v in totals.items()]
    return sorted(out, key=lambda x: x.total, reverse=True)


def top_merchants(txns: list[Transaction], *, n: int = 10) -> list[MerchantStat]:
    spend: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    counts: dict[str, int] = defaultdict(int)
    for t in _eligible(txns):
        if t.amount >= 0:
            continue
        key = _merchant_key(t)
        spend[key] += -t.amount
        counts[key] += 1
    out = [MerchantStat(k, v, counts[k]) for k, v in spend.items()]
    return sorted(out, key=lambda m: m.total, reverse=True)[:n]


def recurring_charges(
    txns: list[Transaction],
    *,
    min_months: int = 3,
    amount_tolerance_pct: float = 5.0,
) -> list[RecurringCharge]:
    """Detect subscriptions: same merchant + amount within ±tolerance% across ≥ min_months."""
    rows = [t for t in _eligible(txns) if t.amount < 0]
    by_merchant: dict[str, list[Transaction]] = defaultdict(list)
    for t in rows:
        by_merchant[_merchant_key(t)].append(t)

    out: list[RecurringCharge] = []
    for merchant, charges in by_merchant.items():
        # bucket by approximate amount
        groups: list[list[Transaction]] = []
        for c in charges:
            placed = False
            for g in groups:
                ref = -g[0].amount
                if ref == 0:
                    continue
                pct = abs(float((-c.amount - ref) / ref)) * 100
                if pct <= amount_tolerance_pct:
                    g.append(c)
                    placed = True
                    break
            if not placed:
                groups.append([c])
        for g in groups:
            months = {(t.txn_date.year, t.txn_date.month) for t in g}
            if len(months) >= min_months:
                avg = sum((-t.amount for t in g), start=Decimal("0")) / Decimal(len(g))
                out.append(RecurringCharge(
                    merchant=merchant,
                    monthly_amount=avg.quantize(Decimal("0.01")),
                    months_seen=len(months),
                    last_seen=max(t.txn_date for t in g),
                ))
    return sorted(out, key=lambda r: r.monthly_amount, reverse=True)
