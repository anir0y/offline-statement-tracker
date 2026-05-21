from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .models import Transaction


@dataclass(frozen=True)
class CategoryRule:
    category: str
    keywords: tuple[str, ...]
    sign: str | None = None  # "debit" | "credit" | None (any)


def load_rules(path: Path) -> list[CategoryRule]:
    raw = yaml.safe_load(Path(path).read_text()) or {}
    out: list[CategoryRule] = []
    for r in raw.get("rules", []):
        out.append(CategoryRule(
            category=r["category"],
            keywords=tuple(k.lower() for k in r.get("keywords", [])),
            sign=r.get("sign"),
        ))
    return out


def categorize(txn: Transaction, rules: list[CategoryRule]) -> str | None:
    body = (txn.description or "").lower()
    for r in rules:
        if r.sign == "debit" and txn.amount >= 0:
            continue
        if r.sign == "credit" and txn.amount <= 0:
            continue
        if any(k in body for k in r.keywords):
            return r.category
    return None


def categorize_all(txns: list[Transaction], rules: list[CategoryRule]) -> dict[str, str | None]:
    """Return {txn_id: category}, leaving txn objects untouched (caller persists)."""
    return {t.id: categorize(t, rules) for t in txns}
