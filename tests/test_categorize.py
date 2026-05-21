from datetime import date
from decimal import Decimal
from pathlib import Path

from ost.categorize import categorize, load_rules
from ost.models import Transaction

CATEGORIES = Path(__file__).resolve().parent.parent / "config" / "categories.yml"


def _txn(desc, amount=Decimal("-100")):
    return Transaction.from_fields(
        account_id="a", txn_date=date(2025, 1, 1), amount=amount,
        description=desc, reference="r", source_file="f.pdf", raw_row={},
    )


def test_food_category():
    rules = load_rules(CATEGORIES)
    assert categorize(_txn("Zomato Order #123"), rules) == "Food & Dining"
    assert categorize(_txn("SWIGGY ORDER 4567"), rules) == "Food & Dining"


def test_salary_requires_credit():
    rules = load_rules(CATEGORIES)
    salary_credit = _txn("SALARY DEC 2024", amount=Decimal("50000"))
    salary_debit = _txn("SALARY DEC 2024", amount=Decimal("-50000"))  # weird, shouldn't match
    assert categorize(salary_credit, rules) == "Salary"
    assert categorize(salary_debit, rules) != "Salary"


def test_unknown_returns_none():
    rules = load_rules(CATEGORIES)
    assert categorize(_txn("XYZ MERCHANT INC"), rules) is None


def test_transport_keyword():
    rules = load_rules(CATEGORIES)
    assert categorize(_txn("UBER INDIA RIDE"), rules) == "Transport"
