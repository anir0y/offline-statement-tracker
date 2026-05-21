from datetime import date
from decimal import Decimal

from ost.db import Database
from ost.models import Transaction


def _make(**overrides):
    base = dict(
        account_id="a", txn_date=date(2025, 1, 1), amount=Decimal("-100"),
        description="x", reference="UTR1", source_file="f.pdf", raw_row={"k": "v"},
    )
    base.update(overrides)
    return Transaction.from_fields(**base)


def test_init_creates_schema(tmp_path):
    db = Database(tmp_path / "t.db")
    db.init_schema()
    assert (tmp_path / "t.db").exists()


def test_upsert_idempotent(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    t = _make()
    assert db.upsert_transactions([t]) == 1
    assert db.upsert_transactions([t]) == 0


def test_list_transactions_round_trip(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    t1 = _make(reference="UTR1")
    t2 = _make(reference="UTR2", amount=Decimal("-200"))
    db.upsert_transactions([t1, t2])
    rows = db.list_transactions(account_id="a")
    assert len(rows) == 2
    assert all(isinstance(r["amount"], Decimal) for r in rows)
    assert {r["reference"] for r in rows} == {"UTR1", "UTR2"}


def test_update_dedup_then_filter(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    t1 = _make(reference="UTR1")
    t2 = _make(reference="UTR2", amount=Decimal("-200"))
    db.upsert_transactions([t1, t2])
    db.update_dedup(t2.id, is_duplicate=True, duplicate_of=t1.id, reason="same_utr")
    all_rows = db.list_transactions()
    active = db.list_transactions(include_duplicates=False)
    assert len(all_rows) == 2
    assert len(active) == 1
    assert active[0]["id"] == t1.id


def test_date_range_filter(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    t_jan = _make(txn_date=date(2025, 1, 5), reference="A")
    t_feb = _make(txn_date=date(2025, 2, 5), reference="B")
    db.upsert_transactions([t_jan, t_feb])
    feb_only = db.list_transactions(start=date(2025, 2, 1), end=date(2025, 2, 28))
    assert len(feb_only) == 1
    assert feb_only[0]["reference"] == "B"


def test_record_statement(tmp_path):
    db = Database(tmp_path / "t.db"); db.init_schema()
    db.record_statement(file_hash="abc", filename="x.pdf", bank="HDFC_BANK", last4="1234", txn_count=42)
    rows = db.list_statements()
    assert len(rows) == 1
    assert rows[0]["txn_count"] == 42
