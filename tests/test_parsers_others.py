from decimal import Decimal
from pathlib import Path

from ost.models import Account
from ost.parsers.axis_bank import AxisBankParser
from ost.parsers.axis_card import AxisCardParser
from ost.parsers.hdfc_card import HDFCCardParser
from ost.parsers.icici_bank import ICICIBankParser
from ost.parsers.kotak_bank import KotakBankParser
from ost.parsers.sbi_bank import SBIBankParser

FIX = Path(__file__).parent / "fixtures" / "pdfs"


def _read(name: str) -> str:
    return (FIX / name).read_text()


def _account(bank: str, *, acct: str = "01", last4: str = "1234") -> Account:
    return Account(id=f"{bank.lower()}_main", type="bank", bank=bank, account_number=f"{acct}{last4}", last4=last4)


# ---------- ICICI Bank ----------

def test_icici_bank_parses_five_rows():
    txns = ICICIBankParser().parse([_read("icici_bank_sample.txt")], account=_account("ICICI_BANK"), source_file="icici_bank_sample.txt")
    assert len(txns) == 5


def test_icici_bank_signs():
    txns = ICICIBankParser().parse([_read("icici_bank_sample.txt")], account=_account("ICICI_BANK"), source_file="icici_bank_sample.txt")
    salary = next(t for t in txns if "SALARY" in t.description)
    zomato = next(t for t in txns if "ZOMATO" in t.description)
    assert salary.amount == Decimal("50000.00")
    assert zomato.amount == Decimal("-250.00")
    assert zomato.balance_after == Decimal("50000.00")


# ---------- SBI Bank ----------

def test_sbi_bank_parses_four_rows():
    txns = SBIBankParser().parse([_read("sbi_bank_sample.txt")], account=_account("SBI_BANK"), source_file="sbi_bank_sample.txt")
    assert len(txns) == 4


def test_sbi_bank_signs():
    txns = SBIBankParser().parse([_read("sbi_bank_sample.txt")], account=_account("SBI_BANK"), source_file="sbi_bank_sample.txt")
    debit = next(t for t in txns if "ZOMATO" in t.description)
    credit = next(t for t in txns if "SALARY" in t.description)
    assert debit.amount == Decimal("-250.00")
    assert credit.amount == Decimal("50000.00")


# ---------- Axis Bank ----------

def test_axis_bank_parses_four_rows():
    txns = AxisBankParser().parse([_read("axis_bank_sample.txt")], account=_account("AXIS_BANK"), source_file="axis_bank_sample.txt")
    assert len(txns) == 4


def test_axis_bank_signs():
    txns = AxisBankParser().parse([_read("axis_bank_sample.txt")], account=_account("AXIS_BANK"), source_file="axis_bank_sample.txt")
    zomato = next(t for t in txns if "ZOMATO" in t.description)
    salary = next(t for t in txns if "SALARY" in t.description)
    assert zomato.amount == Decimal("-250.00")
    assert salary.amount == Decimal("50000.00")


# ---------- Kotak Bank ----------

def test_kotak_bank_parses_four_rows():
    txns = KotakBankParser().parse([_read("kotak_bank_sample.txt")], account=_account("KOTAK_BANK"), source_file="kotak_bank_sample.txt")
    assert len(txns) == 4


def test_kotak_bank_signs():
    txns = KotakBankParser().parse([_read("kotak_bank_sample.txt")], account=_account("KOTAK_BANK"), source_file="kotak_bank_sample.txt")
    debit = next(t for t in txns if "ZOMATO" in t.description)
    credit = next(t for t in txns if "SALARY" in t.description)
    assert debit.amount == Decimal("-250.00")
    assert credit.amount == Decimal("50000.00")


# ---------- HDFC Credit Card ----------

def test_hdfc_card_parses_six_rows():
    acct = Account(id="hdfc_cc", type="card", bank="HDFC_CARD", card_number_last4="5678")
    txns = HDFCCardParser().parse([_read("hdfc_card_sample.txt")], account=acct, source_file="hdfc_card_sample.txt")
    assert len(txns) == 6


def test_hdfc_card_payment_is_credit():
    acct = Account(id="hdfc_cc", type="card", bank="HDFC_CARD", card_number_last4="5678")
    txns = HDFCCardParser().parse([_read("hdfc_card_sample.txt")], account=acct, source_file="hdfc_card_sample.txt")
    payment = next(t for t in txns if "PAYMENT" in t.description)
    zomato = next(t for t in txns if "ZOMATO" in t.description)
    assert payment.amount == Decimal("5000.00")
    assert zomato.amount == Decimal("-250.00")


# ---------- Axis Credit Card ----------

def test_axis_card_parses_five_rows():
    acct = Account(id="axis_cc", type="card", bank="AXIS_CARD", card_number_last4="4321")
    txns = AxisCardParser().parse([_read("axis_card_sample.txt")], account=acct, source_file="axis_card_sample.txt")
    assert len(txns) == 5


def test_axis_card_signs():
    acct = Account(id="axis_cc", type="card", bank="AXIS_CARD", card_number_last4="4321")
    txns = AxisCardParser().parse([_read("axis_card_sample.txt")], account=acct, source_file="axis_card_sample.txt")
    payment = next(t for t in txns if "PAYMENT" in t.description)
    netflix = next(t for t in txns if "NETFLIX" in t.description)
    assert payment.amount == Decimal("5000.00")
    assert netflix.amount == Decimal("-649.00")
