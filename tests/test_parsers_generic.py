from decimal import Decimal

from ost.parsers.generic_llm import GenericLLMParser


def test_generic_llm_parser_uses_injected_extractor():
    fake_rows = [
        {"date": "2024-12-05", "description": "ZOMATO ORDER", "amount": "250.00", "direction": "debit", "reference": "UTR12345", "balance": "49750.00"},
        {"date": "2024-12-07", "description": "SALARY DEC", "amount": "50000.00", "direction": "credit", "reference": None, "balance": None},
        {"date": "bad-date", "description": "SHOULD BE SKIPPED", "amount": "1.00", "direction": "debit"},
        {"date": "2024-12-08", "description": "", "amount": "1.00", "direction": "debit"},  # blank desc skipped
    ]
    parser = GenericLLMParser(extractor=lambda text: fake_rows)
    txns = parser.parse(["raw statement text"], account=None, source_file="x.pdf")
    assert len(txns) == 2
    zomato = next(t for t in txns if "ZOMATO" in t.description)
    salary = next(t for t in txns if "SALARY" in t.description)
    assert zomato.amount == Decimal("-250.00")
    assert salary.amount == Decimal("50000.00")
    assert zomato.balance_after == Decimal("49750.00")
    assert salary.balance_after is None


def test_generic_llm_parser_handles_empty():
    parser = GenericLLMParser(extractor=lambda text: [])
    assert parser.parse(["text"], account=None, source_file="x.pdf") == []
