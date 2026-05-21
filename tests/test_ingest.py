from datetime import date
from decimal import Decimal
from pathlib import Path

from ost import ingest as ingest_mod
from ost.config_loader import PasswordRule, UserConf
from ost.models import Account, Transaction, UserProfile


class _StubParser:
    bank_code = "HDFC_BANK"

    def parse(self, pages, *, account, source_file):
        return [
            Transaction.from_fields(
                account_id=(account.id if account else "unknown"),
                txn_date=date(2025, 1, 5),
                amount=Decimal("-100"),
                description="STUB TXN",
                reference="UTR0001",
                source_file=source_file,
                raw_row={},
            )
        ]


def test_ingest_routes_via_detect_bank(monkeypatch, tmp_path):
    pdf = tmp_path / "stub.pdf"
    pdf.write_bytes(b"fake-pdf-bytes")

    monkeypatch.setattr(ingest_mod, "unlock_and_extract", lambda p, password: ["HDFC BANK STATEMENT A/c 50100000001234"])
    monkeypatch.setattr(ingest_mod, "get_parser", lambda code: _StubParser())
    monkeypatch.setattr(ingest_mod, "autoload_parsers", lambda: None)

    user = UserConf(
        profile=UserProfile(full_name="J"),
        accounts=[Account(id="hdfc_main", type="bank", bank="HDFC_BANK", account_number="50100000001234", last4="1234")],
    )
    rules = [PasswordRule(bank="HDFC_BANK", last4=None, password="pw")]
    result = ingest_mod.ingest_pdf(pdf, passwords=rules, user=user)

    assert result.bank == "HDFC_BANK"
    assert result.last4 == "1234"
    assert len(result.transactions) == 1
    assert result.transactions[0].account_id == "hdfc_main"


def test_ingest_walks_passwords_when_first_fails(monkeypatch, tmp_path):
    pdf = tmp_path / "stub.pdf"
    pdf.write_bytes(b"fake-pdf-bytes")

    attempts: list[str | None] = []

    def fake_unlock(p, password):
        attempts.append(password)
        if password in (None, "wrong1"):
            from ost.pdf_utils import WrongPasswordError
            raise WrongPasswordError("nope")
        return ["HDFC BANK STATEMENT A/c 50100000001234"]

    monkeypatch.setattr(ingest_mod, "unlock_and_extract", fake_unlock)
    monkeypatch.setattr(ingest_mod, "get_parser", lambda code: _StubParser())
    monkeypatch.setattr(ingest_mod, "autoload_parsers", lambda: None)

    rules = [
        PasswordRule(bank="HDFC_BANK", last4=None, password="wrong1"),
        PasswordRule(bank="HDFC_BANK", last4=None, password="right"),
    ]
    user = UserConf(profile=UserProfile(full_name="J"), accounts=[])
    result = ingest_mod.ingest_pdf(pdf, passwords=rules, user=user)

    assert result.used_password is True
    assert "right" in attempts
    assert result.bank == "HDFC_BANK"


def test_ingest_raises_when_no_password_works(monkeypatch, tmp_path):
    pdf = tmp_path / "stub.pdf"; pdf.write_bytes(b"x")

    from ost.pdf_utils import WrongPasswordError

    def always_fail(p, password):
        raise WrongPasswordError("bad")

    monkeypatch.setattr(ingest_mod, "unlock_and_extract", always_fail)
    monkeypatch.setattr(ingest_mod, "autoload_parsers", lambda: None)

    import pytest
    with pytest.raises(WrongPasswordError):
        ingest_mod.ingest_pdf(
            pdf,
            passwords=[PasswordRule(bank=None, last4=None, password="x")],
            user=UserConf(profile=UserProfile(full_name="J"), accounts=[]),
        )
