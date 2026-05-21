"""High-level service helpers wired together for the Streamlit UI.

Keeps Streamlit pages thin and the orchestration logic testable in isolation.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import llm_keys
from ._logging import setup as setup_logging
from .categorize import categorize_all, load_rules
from .config_loader import UserConf, load_passwords, load_user_conf
from .db import Database
from .dedup import run_all as run_dedup
from .ingest import IngestResult, ingest_pdf
from .models import Transaction
from .settings import Settings


@dataclass
class AppContext:
    settings: Settings
    user: UserConf
    db: Database
    passwords: list

    @classmethod
    def boot(cls, *, settings: Settings | None = None) -> "AppContext":
        s = settings or Settings.load()
        s.db_path.parent.mkdir(parents=True, exist_ok=True)
        setup_logging(s.home / "data" / "ostt.log")
        if not s.pass_conf.exists():
            raise FileNotFoundError(f"Missing {s.pass_conf}. Copy config/pass.conf.example and edit it.")
        if not s.user_conf.exists():
            raise FileNotFoundError(f"Missing {s.user_conf}. Copy config/user.conf.example and edit it.")
        db = Database(s.db_path)
        db.init_schema()

        # Hydrate os.environ from config/llm.conf (env vars still win).
        try:
            llm_keys.apply_to_env(llm_keys.load(s.llm_conf), overwrite=False)
        except Exception:  # noqa: BLE001 - never let a bad llm.conf block boot
            pass

        return cls(
            settings=s,
            user=load_user_conf(s.user_conf),
            db=db,
            passwords=load_passwords(s.pass_conf),
        )


def ingest_and_persist(ctx: AppContext, pdf_path: Path) -> IngestResult:
    """Ingest a PDF, persist transactions, and record the statement.

    Re-uploading the same file (same SHA256) is a no-op for transactions
    (PRIMARY KEY collision) and increments the statement's running txn_count
    rather than overwriting. Both are idempotent.
    """
    result = ingest_pdf(pdf_path, passwords=ctx.passwords, user=ctx.user)
    inserted = ctx.db.upsert_transactions(result.transactions)
    ctx.db.record_statement(
        file_hash=result.file_hash,
        filename=pdf_path.name,
        bank=result.bank,
        last4=result.last4,
        txn_count=inserted,
    )
    return result


def recategorize(ctx: AppContext) -> int:
    """Re-run categorization across the whole DB. Returns rows updated."""
    rules = load_rules(ctx.settings.categories_conf) if ctx.settings.categories_conf.exists() else []
    if not rules:
        return 0
    rows = ctx.db.list_transactions()
    # Build Transaction-shaped objects just enough for categorize() to read .description and .amount.
    updated = 0
    for r in rows:
        from .models import Transaction
        t = Transaction(
            id=r["id"], account_id=r["account_id"], txn_date=r["txn_date"],
            amount=r["amount"], description=r["description"],
            source_file=r["source_file"], raw_row=r["raw_row"] if isinstance(r["raw_row"], dict) else {},
        )
        from .categorize import categorize
        new_cat = categorize(t, rules)
        if new_cat != r.get("category"):
            ctx.db.update_category(t.id, new_cat)
            updated += 1
    return updated


def reconcile_dedup(ctx: AppContext) -> int:
    """Re-run dedup across the entire DB. Returns rows flagged."""
    rows = ctx.db.list_transactions(include_duplicates=True)
    txns = []
    for r in rows:
        txns.append(Transaction(
            id=r["id"], account_id=r["account_id"], txn_date=r["txn_date"],
            posted_date=r.get("posted_date"), amount=r["amount"], currency=r.get("currency") or "INR",
            description=r["description"], merchant=r.get("merchant"),
            reference=r.get("reference"), utr=r.get("utr"),
            balance_after=r.get("balance_after"), category=r.get("category"),
            raw_row=r["raw_row"] if isinstance(r["raw_row"], dict) else {},
            source_file=r["source_file"], source_page=r.get("source_page"),
            is_duplicate=r.get("is_duplicate", False),
            duplicate_of=r.get("duplicate_of"), dedup_reason=r.get("dedup_reason"),
        ))
    decisions = run_dedup(txns, user=ctx.user)
    for d in decisions:
        ctx.db.update_dedup(
            d.duplicate_id,
            is_duplicate=(d.reason != "internal_transfer"),
            duplicate_of=d.primary_id if d.reason != "internal_transfer" else None,
            reason=d.reason,
        )
    return len(decisions)
