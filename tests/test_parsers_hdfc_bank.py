from datetime import date
from decimal import Decimal
from pathlib import Path

from ost.models import Account
from ost.parsers.hdfc_bank import HDFCBankParser

FIX = Path(__file__).parent / "fixtures" / "pdfs" / "hdfc_bank_sample.txt"


def _parse():
    text = FIX.read_text()
    p = HDFCBankParser()
    acct = Account(id="hdfc_main", type="bank", bank="HDFC_BANK", account_number="50100000001234", last4="1234")
    return p.parse([text], account=acct, source_file="hdfc_bank_sample.txt")


def test_extracts_six_transactions():
    txns = _parse()
    assert len(txns) == 6


def test_signs_correct():
    txns = _parse()
    by_desc = {t.description[:30]: t for t in txns}
    # Find the salary credit and the Zomato debit
    salary = next(t for t in txns if "SALARY" in t.description)
    assert salary.amount == Decimal("50000.00")
    zomato = next(t for t in txns if "ZOMATO" in t.description)
    assert zomato.amount == Decimal("-250.00")


def test_dates_and_balance():
    txns = _parse()
    z = next(t for t in txns if "ZOMATO" in t.description)
    assert z.txn_date == date(2024, 12, 5)
    assert z.balance_after == Decimal("45750.00")


def test_account_id_uses_user_account():
    txns = _parse()
    assert all(t.account_id == "hdfc_main" for t in txns)


def test_interest_credit_recognized():
    txns = _parse()
    interest = next(t for t in txns if "INT.PD" in t.description)
    assert interest.amount == Decimal("325.50")
