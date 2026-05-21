"""End-to-end pipeline demo that works WITHOUT Streamlit / pandas / pikepdf.

Reads the bundled bank + credit-card text fixtures (these stand in for the
output of `pdf_utils.unlock_and_extract`), runs them through the same parsers,
DB layer, dedup, categorize, and analytics modules the Streamlit UI uses, and
prints the result.

Run:
    PYTHONPATH=src python3 scripts/demo_pipeline.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ost.analytics import (  # noqa: E402
    category_breakdown,
    monthly_spend,
    recurring_charges,
    top_merchants,
)
from ost.categorize import categorize, load_rules  # noqa: E402
from ost.config_loader import UserConf  # noqa: E402
from ost.db import Database  # noqa: E402
from ost.dedup import run_all  # noqa: E402
from ost.models import Account, Transaction, UserProfile  # noqa: E402
from ost.parsers.axis_bank import AxisBankParser  # noqa: E402
from ost.parsers.axis_card import AxisCardParser  # noqa: E402
from ost.parsers.hdfc_bank import HDFCBankParser  # noqa: E402
from ost.parsers.hdfc_card import HDFCCardParser  # noqa: E402
from ost.parsers.icici_bank import ICICIBankParser  # noqa: E402
from ost.parsers.kotak_bank import KotakBankParser  # noqa: E402
from ost.parsers.sbi_bank import SBIBankParser  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "pdfs"
CONFIG = ROOT / "config" / "categories.yml"


def _hr(title: str) -> None:
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


def main() -> None:
    user = UserConf(
        profile=UserProfile(full_name="Jane Doe", dob=None),
        accounts=[
            Account(id="hdfc_main", type="bank", bank="HDFC_BANK", account_number="50100000001234", last4="1234"),
            Account(id="icici_main", type="bank", bank="ICICI_BANK", account_number="001234567890", last4="7890"),
            Account(id="sbi_main", type="bank", bank="SBI_BANK", account_number="30001112223", last4="2223"),
            Account(id="axis_main", type="bank", bank="AXIS_BANK", account_number="919010001234567", last4="4567"),
            Account(id="kotak_main", type="bank", bank="KOTAK_BANK", account_number="1234567890", last4="7890"),
            Account(id="hdfc_cc", type="card", bank="HDFC_CARD", card_number_last4="5678"),
            Account(id="axis_cc", type="card", bank="AXIS_CARD", card_number_last4="4321"),
        ],
    )

    parsers = [
        (HDFCBankParser(), "hdfc_bank_sample.txt", "HDFC_BANK", "1234"),
        (ICICIBankParser(), "icici_bank_sample.txt", "ICICI_BANK", "7890"),
        (SBIBankParser(), "sbi_bank_sample.txt", "SBI_BANK", "2223"),
        (AxisBankParser(), "axis_bank_sample.txt", "AXIS_BANK", "4567"),
        (KotakBankParser(), "kotak_bank_sample.txt", "KOTAK_BANK", "7890"),
        (HDFCCardParser(), "hdfc_card_sample.txt", "HDFC_CARD", "5678"),
        (AxisCardParser(), "axis_card_sample.txt", "AXIS_CARD", "4321"),
    ]

    _hr("Step 1 — Parse fixtures (stands in for PDF unlock + text extraction)")
    all_txns: list[Transaction] = []
    for parser, filename, bank, last4 in parsers:
        text = (FIX / filename).read_text()
        acct = user.find_account(bank=bank, last4=last4)
        txns = parser.parse([text], account=acct, source_file=filename)
        print(f"  {bank:<11}({filename:<25}) → {len(txns):>2} transactions")
        all_txns.extend(txns)
    print(f"\n  TOTAL: {len(all_txns)} transactions across {len(parsers)} statements")

    _hr("Step 2 — Categorize using config/categories.yml")
    rules = load_rules(CONFIG)
    cats: dict[str, str | None] = {t.id: categorize(t, rules) for t in all_txns}
    all_txns = [t.model_copy(update={"category": cats[t.id]}) for t in all_txns]
    by_cat: dict[str, int] = {}
    for c in cats.values():
        by_cat[c or "Uncategorized"] = by_cat.get(c or "Uncategorized", 0) + 1
    for c, n in sorted(by_cat.items(), key=lambda kv: -kv[1]):
        print(f"  {c:<25} {n} txns")

    _hr("Step 3 — Persist to SQLite + run deduplication")
    with tempfile.TemporaryDirectory() as td:
        db = Database(Path(td) / "demo.db")
        db.init_schema()
        inserted = db.upsert_transactions(all_txns)
        print(f"  Inserted {inserted} rows into {db.path}")

        decisions = run_all(all_txns, user=user)
        print(f"  Dedup decisions: {len(decisions)}")
        for d in decisions:
            print(f"    - {d.reason:<30} primary={d.primary_id[:8]}  dup={d.duplicate_id[:8]}")
            db.update_dedup(
                d.duplicate_id,
                is_duplicate=(d.reason != "internal_transfer"),
                duplicate_of=d.primary_id if d.reason != "internal_transfer" else None,
                reason=d.reason,
            )

        rows = db.list_transactions(include_duplicates=False)
        re_txns = [
            Transaction(
                id=r["id"], account_id=r["account_id"], txn_date=r["txn_date"],
                amount=r["amount"], description=r["description"],
                category=r.get("category"), reference=r.get("reference"),
                utr=r.get("utr"), raw_row=r["raw_row"], source_file=r["source_file"],
                is_duplicate=r.get("is_duplicate", False), dedup_reason=r.get("dedup_reason"),
            )
            for r in rows
        ]

        _hr("Step 4 — Monthly spend")
        for m in monthly_spend(re_txns):
            print(f"  {m.month}   spend ₹{-m.debit_total:>10,.2f}   credits ₹{m.credit_total:>10,.2f}   net ₹{m.net:>10,.2f}")

        _hr("Step 5 — Spend by category")
        for c in category_breakdown(re_txns):
            print(f"  {c.category:<25} ₹{c.total:>10,.2f}   {c.pct:>5.1f}%")

        _hr("Step 6 — Top merchants")
        for m in top_merchants(re_txns, n=10):
            print(f"  {m.merchant:<40} ₹{m.total:>10,.2f}   ({m.txn_count} txns)")

        _hr("Step 7 — Recurring charges (≥3 months at same amount ±5%)")
        rc = recurring_charges(re_txns, min_months=2)  # only 1 month in fixtures so lower threshold
        if not rc:
            print("  (none detected — fixtures only span a single month)")
        for r in rc:
            print(f"  {r.merchant:<40} ~₹{r.monthly_amount:>8,.2f} / month   seen {r.months_seen} months")

    _hr("Done")
    print("Streamlit UI requires `pip install -r requirements.txt` (network).")
    print("The CLI demo above exercises the same modules the UI uses internally.")


if __name__ == "__main__":
    main()
