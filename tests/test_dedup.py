from datetime import date
from decimal import Decimal

from ost.config_loader import UserConf
from ost.dedup import (
    dedup_by_utr,
    dedup_internal_account_refs,
    dedup_self_transfers,
    run_all,
)
from ost.models import Account, Transaction, UserProfile


def _txn(**overrides):
    base = dict(
        account_id="a",
        txn_date=date(2025, 1, 5),
        amount=Decimal("-100.00"),
        description="x",
        reference="REF",
        source_file="f.pdf",
        raw_row={},
    )
    base.update(overrides)
    return Transaction.from_fields(**base)


def _user(accounts=()):
    return UserConf(profile=UserProfile(full_name="J"), accounts=list(accounts))


# ---------- same UTR ----------

def test_dedup_by_utr_pairs_two_legs():
    t1 = _txn(account_id="a", utr="UTR111", reference="r1")
    t2 = _txn(account_id="b", utr="UTR111", amount=Decimal("100.00"), reference="r2")
    decisions = dedup_by_utr([t1, t2])
    assert len(decisions) == 1
    assert decisions[0].reason == "same_utr"


def test_dedup_by_utr_ignores_unique():
    t1 = _txn(utr="UTR111")
    t2 = _txn(utr="UTR222", reference="other")
    assert dedup_by_utr([t1, t2]) == []


# ---------- self transfer ----------

def test_self_transfer_same_date_internal_accounts():
    user = _user([
        Account(id="a", type="bank", bank="HDFC_BANK", account_number="11111111"),
        Account(id="b", type="bank", bank="ICICI_BANK", account_number="22222222"),
    ])
    debit = _txn(account_id="a", amount=Decimal("-5000.00"), reference="r1")
    credit = _txn(account_id="b", amount=Decimal("5000.00"), reference="r2")
    decisions = dedup_self_transfers([debit, credit], user=user)
    assert len(decisions) == 1
    assert decisions[0].reason == "self_transfer_time_amount"
    assert decisions[0].primary_id == debit.id
    assert decisions[0].duplicate_id == credit.id


def test_self_transfer_uses_5min_window_when_time_present():
    user = _user([
        Account(id="a", type="bank", bank="HDFC_BANK", account_number="11111111"),
        Account(id="b", type="bank", bank="ICICI_BANK", account_number="22222222"),
    ])
    debit = _txn(account_id="a", amount=Decimal("-5000.00"), reference="r1",
                 raw_row={"line": "UPI/X 12:30:00"})
    credit_close = _txn(account_id="b", amount=Decimal("5000.00"), reference="r2",
                        raw_row={"line": "UPI/Y 12:32:00"})
    credit_far = _txn(account_id="b", amount=Decimal("5000.00"), reference="r3",
                      raw_row={"line": "UPI/Z 18:00:00"}, txn_date=date(2025, 1, 5))
    decisions = dedup_self_transfers([debit, credit_close, credit_far], user=user, window_minutes=5)
    assert len(decisions) == 1
    assert decisions[0].duplicate_id == credit_close.id


def test_self_transfer_skips_external_accounts():
    user = _user([Account(id="a", type="bank", bank="HDFC_BANK", account_number="11111111")])
    debit = _txn(account_id="a", amount=Decimal("-5000.00"), reference="r1")
    credit_external = _txn(account_id="external_b", amount=Decimal("5000.00"), reference="r2")
    assert dedup_self_transfers([debit, credit_external], user=user) == []


# ---------- internal account ref in narration ----------

def test_internal_account_ref_flagged():
    user = _user([
        Account(id="a", type="bank", bank="HDFC_BANK", account_number="50100123456789"),
        Account(id="b", type="bank", bank="ICICI_BANK", account_number="001234567890"),
    ])
    t = _txn(account_id="a", description="NEFT TO 001234567890 SELF TRANSFER", amount=Decimal("-5000.00"))
    decisions = dedup_internal_account_refs([t], user=user)
    assert len(decisions) == 1
    assert decisions[0].reason == "internal_transfer"


def test_internal_account_ref_card_last4_works():
    user = _user([Account(id="cc", type="card", bank="HDFC_CARD", card_number_last4="5678")])
    t = _txn(description="CC PAYMENT XX5678", account_id="a", amount=Decimal("-1000"))
    decisions = dedup_internal_account_refs([t], user=user)
    assert len(decisions) == 1


# ---------- run_all wiring ----------

def test_run_all_combines_strategies():
    user = _user([
        Account(id="a", type="bank", bank="HDFC_BANK", account_number="11111111"),
        Account(id="b", type="bank", bank="ICICI_BANK", account_number="22222222"),
    ])
    t1 = _txn(account_id="a", amount=Decimal("-5000.00"), utr="UTR1", reference="r1")
    t2 = _txn(account_id="b", amount=Decimal("5000.00"), utr="UTR1", reference="r2")
    decisions = run_all([t1, t2], user=user)
    # UTR dedup catches it first; self-transfer should not re-flag the same id.
    reasons = [d.reason for d in decisions]
    assert "same_utr" in reasons
    # the credit leg should appear at most once as a duplicate
    dup_ids = [d.duplicate_id for d in decisions if d.reason in ("same_utr", "self_transfer_time_amount")]
    assert dup_ids.count(t2.id) == 1
