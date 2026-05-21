from datetime import date
from decimal import Decimal

from ost.config_loader import PasswordRule, UserConf
from ost.db import Database
from ost.models import Account, Transaction, UserProfile
from ost.validation import (
    has_errors,
    run_all_validations,
    validate_data,
    validate_password_rules,
    validate_user_conf,
)


def _user(*accounts) -> UserConf:
    return UserConf(profile=UserProfile(full_name="Jane Doe"), accounts=list(accounts))


def test_user_conf_clean():
    u = _user(
        Account(id="hdfc_main", type="bank", bank="HDFC_BANK", account_number="50100000001234", last4="1234"),
        Account(id="hdfc_cc", type="card", bank="HDFC_CARD", card_number_last4="5678"),
    )
    assert validate_user_conf(u) == []


def test_user_conf_duplicate_id_is_error():
    u = _user(
        Account(id="dup", type="bank", bank="HDFC_BANK", account_number="1", last4="0001"),
        Account(id="dup", type="bank", bank="ICICI_BANK", account_number="2", last4="0002"),
    )
    issues = validate_user_conf(u)
    codes = [i.code for i in issues]
    assert "ACCOUNT_DUP_ID" in codes
    assert has_errors(issues)


def test_card_missing_last4_is_error():
    u = _user(Account(id="cc", type="card", bank="HDFC_CARD"))
    issues = validate_user_conf(u)
    assert any(i.code == "CARD_MISSING_LAST4" for i in issues)


def test_pan_format_warning():
    u = UserConf(
        profile=UserProfile(full_name="Jane Doe", pan="BADPAN"),
        accounts=[Account(id="a", type="bank", bank="HDFC_BANK", account_number="1", last4="0001")],
    )
    issues = validate_user_conf(u)
    assert any(i.code == "PAN_BAD_FORMAT" for i in issues)


def test_password_rule_placeholder_is_error():
    rules = [PasswordRule(bank="HDFC_BANK", last4=None, password="REPLACE_WITH_REAL_PASSWORD")]
    u = _user(Account(id="x", type="bank", bank="HDFC_BANK", account_number="1", last4="0001"))
    issues = validate_password_rules(rules, u)
    assert any(i.code == "PASS_PLACEHOLDER" for i in issues)
    assert has_errors(issues)


def test_password_rule_no_match_warning():
    rules = [PasswordRule(bank="HDFC_BANK", last4="0001", password="pw")]
    u = _user(Account(id="other", type="bank", bank="ICICI_BANK", account_number="1", last4="0002"))
    issues = validate_password_rules(rules, u)
    assert any(i.code == "PASS_NO_RULE_FOR_ACCOUNT" for i in issues)


def test_data_orphan_dedup_pointer(tmp_path):
    db = Database(tmp_path / "v.db")
    db.init_schema()
    t = Transaction.from_fields(
        account_id="a", txn_date=date(2025, 1, 1), amount=Decimal("-100"),
        description="x", reference="r", source_file="f.pdf", raw_row={},
    )
    db.upsert_transactions([t])
    db.update_dedup(t.id, is_duplicate=True, duplicate_of="ghost_id_does_not_exist", reason="same_utr")
    issues = validate_data(db)
    assert any(i.code == "DUP_ORPHAN" for i in issues)


def test_data_clean_passes(tmp_path):
    db = Database(tmp_path / "v.db")
    db.init_schema()
    t1 = Transaction.from_fields(
        account_id="a", txn_date=date(2025, 1, 1), amount=Decimal("-100"),
        description="x", reference="r1", source_file="f.pdf", raw_row={},
    )
    t2 = Transaction.from_fields(
        account_id="a", txn_date=date(2025, 1, 2), amount=Decimal("-50"),
        description="y", reference="r2", source_file="f.pdf", raw_row={},
    )
    db.upsert_transactions([t1, t2])
    db.update_dedup(t2.id, is_duplicate=True, duplicate_of=t1.id, reason="same_utr")
    issues = validate_data(db)
    assert not has_errors(issues), [str(i) for i in issues]


def test_run_all_validations_aggregates(tmp_path):
    u = _user(Account(id="a", type="bank", bank="HDFC_BANK", account_number="1", last4="0001"))
    rules = [PasswordRule(bank="HDFC_BANK", last4=None, password="REPLACE_WITH_REAL_PASSWORD")]
    db = Database(tmp_path / "v.db")
    db.init_schema()
    issues = run_all_validations(user=u, passwords=rules, db=db)
    assert any(i.code == "PASS_PLACEHOLDER" for i in issues)
