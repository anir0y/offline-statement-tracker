"""Demo data seeder.

Runs the bundled bank/CC text fixtures through the real parsers and persists
into the live DB. Lets new users explore the UI without needing PDFs.
"""
from __future__ import annotations

from pathlib import Path

from .config_loader import UserConf
from .db import Database
from .dedup import run_all
from .models import Account, Transaction, UserProfile
from .parsers.axis_bank import AxisBankParser
from .parsers.axis_card import AxisCardParser
from .parsers.hdfc_bank import HDFCBankParser
from .parsers.hdfc_card import HDFCCardParser
from .parsers.icici_bank import ICICIBankParser
from .parsers.kotak_bank import KotakBankParser
from .parsers.sbi_bank import SBIBankParser

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "pdfs"

DEMO_ACCOUNTS = [
    Account(id="demo_hdfc_main", type="bank", bank="HDFC_BANK", account_number="50100000001234", last4="1234", nickname="HDFC Savings (demo)"),
    Account(id="demo_icici_main", type="bank", bank="ICICI_BANK", account_number="001234567890", last4="7890", nickname="ICICI Savings (demo)"),
    Account(id="demo_sbi_main", type="bank", bank="SBI_BANK", account_number="30001112223", last4="2223", nickname="SBI Savings (demo)"),
    Account(id="demo_axis_main", type="bank", bank="AXIS_BANK", account_number="919010001234567", last4="4567", nickname="Axis Savings (demo)"),
    Account(id="demo_kotak_main", type="bank", bank="KOTAK_BANK", account_number="1234567890", last4="7890", nickname="Kotak Savings (demo)"),
    Account(id="demo_hdfc_cc", type="card", bank="HDFC_CARD", card_number_last4="5678", nickname="HDFC Regalia (demo)"),
    Account(id="demo_axis_cc", type="card", bank="AXIS_CARD", card_number_last4="4321", nickname="Axis Magnus (demo)"),
]

PARSERS = [
    (HDFCBankParser(), "hdfc_bank_sample.txt", "HDFC_BANK", "1234"),
    (ICICIBankParser(), "icici_bank_sample.txt", "ICICI_BANK", "7890"),
    (SBIBankParser(), "sbi_bank_sample.txt", "SBI_BANK", "2223"),
    (AxisBankParser(), "axis_bank_sample.txt", "AXIS_BANK", "4567"),
    (KotakBankParser(), "kotak_bank_sample.txt", "KOTAK_BANK", "7890"),
    (HDFCCardParser(), "hdfc_card_sample.txt", "HDFC_CARD", "5678"),
    (AxisCardParser(), "axis_card_sample.txt", "AXIS_CARD", "4321"),
]


def seed(db: Database, user: UserConf) -> dict:
    """Insert demo transactions. Uses user's real accounts where bank/last4 match,
    otherwise creates `unknown_<bank>_<last4>` ids so they still surface in the UI.
    """
    all_txns: list[Transaction] = []
    breakdown: dict[str, int] = {}
    demo_lookup = {(a.bank, a.effective_last4): a for a in DEMO_ACCOUNTS}

    for parser, filename, bank, last4 in PARSERS:
        text = (FIX / filename).read_text()
        acct = user.find_account(bank=bank, last4=last4) or demo_lookup.get((bank, last4))
        txns = parser.parse([text], account=acct, source_file=filename)
        all_txns.extend(txns)
        breakdown[bank] = len(txns)

    inserted = db.upsert_transactions(all_txns)
    for filename in {f for _, f, _, _ in PARSERS}:
        bank = next((b for _, f, b, _ in PARSERS if f == filename))
        last4 = next((l for _, f, _, l in PARSERS if f == filename))
        count = sum(1 for t in all_txns if t.source_file == filename)
        db.record_statement(
            file_hash=f"demo_{filename}",
            filename=f"DEMO/{filename}",
            bank=bank,
            last4=last4,
            txn_count=count,
        )

    # dedup against the combined user + demo account set
    demo_user = UserConf(
        profile=user.profile,
        accounts=list(user.accounts) + DEMO_ACCOUNTS,
    )
    decisions = run_all(all_txns, user=demo_user)
    for d in decisions:
        db.update_dedup(
            d.duplicate_id,
            is_duplicate=(d.reason != "internal_transfer"),
            duplicate_of=d.primary_id if d.reason != "internal_transfer" else None,
            reason=d.reason,
        )

    return {
        "inserted": inserted,
        "total_txns": len(all_txns),
        "dedup_flagged": len(decisions),
        "breakdown": breakdown,
    }


def clear(db: Database) -> int:
    """Remove all demo transactions (those with source_file starting 'DEMO/' or matching fixture names)."""
    import sqlite3
    with sqlite3.connect(db.path) as c:
        cur = c.execute(
            "DELETE FROM transactions WHERE source_file IN (?,?,?,?,?,?,?)",
            tuple(f for _, f, _, _ in PARSERS),
        )
        c.execute(
            "DELETE FROM uploaded_statements WHERE filename LIKE 'DEMO/%'",
        )
        return cur.rowcount
