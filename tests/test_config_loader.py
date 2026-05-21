from pathlib import Path

from ost.config_loader import load_passwords, load_user_conf, resolve_password

FIX = Path(__file__).parent / "fixtures"


def test_password_precedence():
    pwds = load_passwords(FIX / "pass.conf.test.yml")
    assert resolve_password(pwds, bank="HDFC_BANK", last4="1234") == "EXACT"
    assert resolve_password(pwds, bank="HDFC_BANK", last4="5678") == "BANK_ONLY"
    assert resolve_password(pwds, bank="ICICI_BANK", last4="9999") == "LAST4_ONLY"
    assert resolve_password(pwds, bank="SBI_BANK", last4="0000") == "DEFAULT"


def test_resolve_returns_none_when_no_rules():
    assert resolve_password([], bank="X", last4="1234") is None


def test_user_conf_indices():
    uc = load_user_conf(FIX / "user.conf.test.yml")
    assert uc.find_account(bank="HDFC_BANK", last4="1234").id == "hdfc_main"
    assert uc.find_account(bank="HDFC_CARD", last4="5678").id == "hdfc_cc"
    assert uc.find_account(bank="UNKNOWN", last4="0000") is None
    assert "50100000001234" in uc.internal_account_numbers
    assert "5678" in uc.internal_card_last4


def test_user_conf_profile_parsed():
    uc = load_user_conf(FIX / "user.conf.test.yml")
    assert uc.profile.full_name == "Jane Doe"
    assert uc.profile.dob.isoformat() == "1990-01-15"
