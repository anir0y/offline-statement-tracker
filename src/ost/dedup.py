"""Deduplication strategies for self-transfers and double-imports.

PDF statements typically lack txn time of day, so the "Δ 5 min" rule from the
agenda degrades in practice to:

    same date + opposite sign + same |amount| + both accounts internal

When time-of-day IS present in a raw row (e.g. UPI narration "...12:34"), we
still apply the 5-minute window. Otherwise we fall back to the date rule and
flag this via `dedup_reason`.

Outputs:
    - `is_duplicate=True` is set on the *secondary* peer (kept in DB for audit
      but excluded from spend totals by default).
    - `duplicate_of` points to the primary peer id.
    - `dedup_reason` is one of:
        - "same_utr"
        - "self_transfer_time_amount"
        - "internal_transfer"
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Iterable

from .config_loader import UserConf
from .models import Transaction


@dataclass
class DedupDecision:
    primary_id: str
    duplicate_id: str
    reason: str


# ---------------------------------------------------------------------------
# 1. Same-UTR dedup
# ---------------------------------------------------------------------------

def dedup_by_utr(txns: list[Transaction]) -> list[DedupDecision]:
    """Mark transactions sharing the same UTR as duplicates of each other."""
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for t in txns:
        if t.is_duplicate:
            continue
        if t.utr:
            groups[t.utr].append(t)
    decisions: list[DedupDecision] = []
    for utr, peers in groups.items():
        if len(peers) < 2:
            continue
        primary = sorted(peers, key=lambda x: (x.txn_date, x.id))[0]
        for p in peers:
            if p.id == primary.id:
                continue
            decisions.append(DedupDecision(primary.id, p.id, "same_utr"))
    return decisions


# ---------------------------------------------------------------------------
# 2. Self-transfer dedup (time-window + amount)
# ---------------------------------------------------------------------------

TIME_RX = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b")


def _txn_datetime(t: Transaction) -> datetime:
    """Return a datetime, using midnight if no time-of-day was parsed."""
    time_text = " ".join(str(v) for v in t.raw_row.values() if isinstance(v, str))
    m = TIME_RX.search(time_text)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        ss = int(m.group(3) or 0)
        return datetime.combine(t.txn_date, datetime.min.time()).replace(hour=hh, minute=mm, second=ss)
    return datetime.combine(t.txn_date, datetime.min.time())


def dedup_self_transfers(
    txns: list[Transaction],
    *,
    user: UserConf,
    window_minutes: int = 5,
) -> list[DedupDecision]:
    """Pair up debits on one user-owned account with credits of the same magnitude on another."""
    user_account_ids = {a.id for a in user.accounts}
    decisions: list[DedupDecision] = []
    used: set[str] = set()

    debits = [t for t in txns if t.amount < 0 and t.account_id in user_account_ids and not t.is_duplicate]
    credits = [t for t in txns if t.amount > 0 and t.account_id in user_account_ids and not t.is_duplicate]

    # Bucket credits by |amount| for O(N) pairing.
    credit_index: dict[Decimal, list[Transaction]] = defaultdict(list)
    for c in credits:
        credit_index[c.amount].append(c)

    for d in debits:
        mag = -d.amount
        candidates = credit_index.get(mag, [])
        if not candidates:
            continue
        d_dt = _txn_datetime(d)
        best: Transaction | None = None
        best_gap: timedelta = timedelta(days=10_000)
        for c in candidates:
            if c.id in used or c.account_id == d.account_id:
                continue
            gap = abs(_txn_datetime(c) - d_dt)
            if gap <= timedelta(minutes=window_minutes) and gap < best_gap:
                best, best_gap = c, gap
            elif c.txn_date == d.txn_date and best is None:
                # Fallback when no time-of-day is available: same-date match.
                best, best_gap = c, timedelta(0)
        if best is None:
            continue
        used.add(best.id)
        used.add(d.id)
        # Primary = the debit (the outgoing leg), duplicate = the matching credit.
        decisions.append(DedupDecision(d.id, best.id, "self_transfer_time_amount"))
    return decisions


# ---------------------------------------------------------------------------
# 3. Internal-account-number dedup
# ---------------------------------------------------------------------------

def dedup_internal_account_refs(
    txns: list[Transaction],
    *,
    user: UserConf,
) -> list[DedupDecision]:
    """Flag transactions whose narration/reference mentions another internal account.

    These are kept in the DB (auditable) but excluded from spend totals by the
    analytics layer.
    """
    internals = {n for n in user.internal_account_numbers if n and len(n) >= 4}
    internals.update(user.internal_card_last4)
    if not internals:
        return []
    decisions: list[DedupDecision] = []
    for t in txns:
        if t.is_duplicate:
            continue
        haystack = f"{t.description} {t.reference or ''}"
        for ref in internals:
            if ref and ref in haystack:
                decisions.append(DedupDecision(t.id, t.id, "internal_transfer"))
                break
    return decisions


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def run_all(
    txns: list[Transaction],
    *,
    user: UserConf,
    window_minutes: int = 5,
) -> list[DedupDecision]:
    """Apply all dedup strategies in order; return aggregated decisions."""
    out: list[DedupDecision] = []
    seen_dups: set[str] = set()

    for strategy in (
        lambda ts: dedup_by_utr(ts),
        lambda ts: dedup_self_transfers(ts, user=user, window_minutes=window_minutes),
        lambda ts: dedup_internal_account_refs(ts, user=user),
    ):
        decisions = strategy(txns)
        for d in decisions:
            if d.duplicate_id in seen_dups and d.reason != "internal_transfer":
                continue
            out.append(d)
            seen_dups.add(d.duplicate_id)
    return out
