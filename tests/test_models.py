from datetime import date
from decimal import Decimal

from ost.models import Account, Transaction


def _txn(**overrides):
    base = dict(
        account_id="hdfc_sb_main",
        txn_date=date(2025, 1, 15),
        amount=Decimal("-1234.56"),
        description="UPI/abc/xyz",
        reference="UTR123456",
        source_file="abc.pdf",
        raw_row={},
    )
    base.update(overrides)
    return Transaction.from_fields(**base)


def test_id_is_deterministic():
    assert _txn().id == _txn().id


def test_id_changes_with_amount():
    assert _txn().id != _txn(amount=Decimal("-1234.57")).id


def test_id_changes_with_reference():
    assert _txn().id != _txn(reference="UTR999999").id


def test_account_effective_last4_prefers_explicit():
    a = Account(id="x", type="bank", bank="HDFC_BANK", account_number="50100000001234", last4="9999")
    assert a.effective_last4 == "9999"


def test_account_effective_last4_falls_back_to_account_number():
    a = Account(id="x", type="bank", bank="HDFC_BANK", account_number="50100000001234")
    assert a.effective_last4 == "1234"


def test_card_account_uses_card_last4():
    a = Account(id="cc", type="card", bank="HDFC_CARD", card_number_last4="5678")
    assert a.effective_last4 == "5678"
