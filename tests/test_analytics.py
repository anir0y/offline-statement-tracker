from datetime import date
from decimal import Decimal

from ost.analytics import (
    category_breakdown,
    monthly_spend,
    recurring_charges,
    top_merchants,
)
from ost.models import Transaction


def _txn(month, day, amount, *, desc="x", category=None, is_duplicate=False, dedup_reason=None):
    return Transaction.from_fields(
        account_id="a",
        txn_date=date(2025, month, day),
        amount=Decimal(str(amount)),
        description=desc,
        reference=f"R-{month}-{day}-{amount}",
        source_file="f.pdf",
        raw_row={},
    ).model_copy(update={"category": category, "is_duplicate": is_duplicate, "dedup_reason": dedup_reason})


def test_monthly_spend_buckets():
    txns = [
        _txn(1, 5, -100, desc="a"),
        _txn(1, 6, -200, desc="b"),
        _txn(1, 7, 1000, desc="c"),
        _txn(2, 5, -300, desc="d"),
    ]
    months = monthly_spend(txns)
    jan = next(m for m in months if m.month == "2025-01")
    feb = next(m for m in months if m.month == "2025-02")
    assert jan.debit_total == Decimal("-300")
    assert jan.credit_total == Decimal("1000")
    assert jan.net == Decimal("700")
    assert feb.debit_total == Decimal("-300")


def test_excludes_duplicates_and_internal_transfers():
    txns = [
        _txn(1, 5, -100),
        _txn(1, 6, -200, is_duplicate=True),
        _txn(1, 7, -50, dedup_reason="internal_transfer"),
    ]
    [jan] = monthly_spend(txns)
    assert jan.debit_total == Decimal("-100")


def test_category_breakdown_percents_sum_100():
    txns = [
        _txn(1, 5, -100, category="Food & Dining"),
        _txn(1, 6, -300, category="Transport"),
        _txn(1, 7, -100, category=None),  # falls into Uncategorized
    ]
    rows = category_breakdown(txns)
    assert abs(sum(r.pct for r in rows) - 100.0) < 0.01
    assert rows[0].category == "Transport"


def test_top_merchants_orders_by_total():
    txns = [
        _txn(1, 5, -100, desc="ZOMATO ORDER 1"),
        _txn(1, 6, -150, desc="ZOMATO ORDER 2"),
        _txn(1, 7, -800, desc="AMAZON RETAIL"),
    ]
    rows = top_merchants(txns, n=10)
    assert rows[0].merchant.startswith("AMAZON")
    z = next(r for r in rows if r.merchant.startswith("ZOMATO"))
    assert z.txn_count == 2
    assert z.total == Decimal("250")


def test_recurring_charges_detect_subscription():
    txns = [
        _txn(1, 15, -649, desc="NETFLIX SUBSCRIPTION"),
        _txn(2, 15, -649, desc="NETFLIX SUBSCRIPTION"),
        _txn(3, 15, -649, desc="NETFLIX SUBSCRIPTION"),
        _txn(4, 15, -649, desc="NETFLIX SUBSCRIPTION"),
        _txn(1, 1, -100, desc="ONE OFF MERCHANT"),
    ]
    rows = recurring_charges(txns, min_months=3)
    assert len(rows) == 1
    assert rows[0].merchant.startswith("NETFLIX")
    assert rows[0].months_seen == 4
