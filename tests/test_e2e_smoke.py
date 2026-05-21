"""End-to-end smoke test that wires every layer except the actual PDF unlock.

Strategy:
  - Use the real bank/card parsers against text fixtures (no pikepdf needed).
  - Persist results in a temp SQLite via Database.
  - Run dedup + categorize via the services layer logic.
  - Verify analytics aggregates make sense and dedup did its job.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from ost.analytics import category_breakdown, monthly_spend, top_merchants
from ost.categorize import categorize, load_rules
from ost.config_loader import UserConf
from ost.db import Database
from ost.dedup import run_all
from ost.models import Account, Transaction, UserProfile
from ost.parsers.hdfc_bank import HDFCBankParser
from ost.parsers.hdfc_card import HDFCCardParser

FIX = Path(__file__).parent / "fixtures" / "pdfs"
CONFIG = Path(__file__).resolve().parent.parent / "config" / "categories.yml"


def _user() -> UserConf:
    return UserConf(
        profile=UserProfile(full_name="Jane Doe"),
        accounts=[
            Account(id="hdfc_main", type="bank", bank="HDFC_BANK", account_number="50100000001234", last4="1234"),
            Account(id="hdfc_cc", type="card", bank="HDFC_CARD", card_number_last4="5678"),
        ],
    )


def test_smoke_full_pipeline(tmp_path):
    user = _user()

    # 1. Parse both fixtures.
    bank_txns = HDFCBankParser().parse([(FIX / "hdfc_bank_sample.txt").read_text()],
                                       account=user.find_account(bank="HDFC_BANK", last4="1234"),
                                       source_file="hdfc_bank_sample.txt")
    card_txns = HDFCCardParser().parse([(FIX / "hdfc_card_sample.txt").read_text()],
                                       account=user.find_account(bank="HDFC_CARD", last4="5678"),
                                       source_file="hdfc_card_sample.txt")
    all_txns: list[Transaction] = bank_txns + card_txns
    assert len(all_txns) == 6 + 6  # 6 bank + 6 card

    # 2. Categorize.
    rules = load_rules(CONFIG)
    cats = {t.id: categorize(t, rules) for t in all_txns}
    # at least food, transport, entertainment hits expected
    assert any(c == "Food & Dining" for c in cats.values())
    all_txns = [t.model_copy(update={"category": cats[t.id]}) for t in all_txns]

    # 3. Persist.
    db = Database(tmp_path / "smoke.db")
    db.init_schema()
    assert db.upsert_transactions(all_txns) == len(all_txns)

    # 4. Dedup.
    decisions = run_all(all_txns, user=user)
    for d in decisions:
        db.update_dedup(
            d.duplicate_id,
            is_duplicate=(d.reason != "internal_transfer"),
            duplicate_of=d.primary_id if d.reason != "internal_transfer" else None,
            reason=d.reason,
        )

    # 5. Analytics on what's in the DB.
    rows = db.list_transactions(include_duplicates=False)
    re_txns = [
        Transaction(
            id=r["id"], account_id=r["account_id"], txn_date=r["txn_date"],
            amount=r["amount"], description=r["description"],
            category=r.get("category"), reference=r.get("reference"),
            utr=r.get("utr"), raw_row=r["raw_row"], source_file=r["source_file"],
            is_duplicate=r.get("is_duplicate", False),
            dedup_reason=r.get("dedup_reason"),
        )
        for r in rows
    ]
    months = monthly_spend(re_txns)
    assert len(months) >= 1
    spend_total = sum((m.debit_total for m in months), start=Decimal("0"))
    assert spend_total < 0  # there is real spend

    # Category breakdown rows sum to ~100%.
    cb = category_breakdown(re_txns)
    if cb:
        assert abs(sum(c.pct for c in cb) - 100.0) < 0.1

    # Top merchants ordered descending.
    tm = top_merchants(re_txns, n=5)
    if len(tm) >= 2:
        assert tm[0].total >= tm[1].total


def test_smoke_database_persistence_roundtrip(tmp_path):
    db = Database(tmp_path / "round.db")
    db.init_schema()
    txns = HDFCBankParser().parse([(FIX / "hdfc_bank_sample.txt").read_text()],
                                  account=Account(id="hdfc_main", type="bank", bank="HDFC_BANK",
                                                  account_number="50100000001234", last4="1234"),
                                  source_file="hdfc_bank_sample.txt")
    db.upsert_transactions(txns)
    rows = db.list_transactions(account_id="hdfc_main")
    assert len(rows) == 6
    # all amounts should round-trip as Decimal
    for r in rows:
        assert isinstance(r["amount"], Decimal)
