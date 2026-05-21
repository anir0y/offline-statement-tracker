from __future__ import annotations

import json
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Iterable

from .models import Transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
  id TEXT PRIMARY KEY,
  account_id TEXT NOT NULL,
  txn_date TEXT NOT NULL,
  posted_date TEXT,
  amount TEXT NOT NULL,
  currency TEXT NOT NULL DEFAULT 'INR',
  description TEXT NOT NULL,
  merchant TEXT,
  reference TEXT,
  utr TEXT,
  balance_after TEXT,
  category TEXT,
  raw_row TEXT NOT NULL,
  source_file TEXT NOT NULL,
  source_page INTEGER,
  is_duplicate INTEGER NOT NULL DEFAULT 0,
  duplicate_of TEXT,
  dedup_reason TEXT,
  inserted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_txn_account_date ON transactions(account_id, txn_date);
CREATE INDEX IF NOT EXISTS ix_txn_utr ON transactions(utr);
CREATE INDEX IF NOT EXISTS ix_txn_amount_date ON transactions(amount, txn_date);

CREATE TABLE IF NOT EXISTS uploaded_statements (
  file_hash TEXT PRIMARY KEY,
  filename TEXT NOT NULL,
  bank TEXT NOT NULL,
  last4 TEXT,
  uploaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  txn_count INTEGER NOT NULL DEFAULT 0
);
"""


def _row_to_dict(row: sqlite3.Row) -> dict:
    return {k: row[k] for k in row.keys()}


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=10.0, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode = WAL")
        c.execute("PRAGMA synchronous = NORMAL")
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def init_schema(self) -> None:
        with self._conn() as c:
            c.executescript("BEGIN;\n" + SCHEMA + "\nCOMMIT;")

    def upsert_transactions(self, txns: Iterable[Transaction]) -> int:
        txns = list(txns)
        if not txns:
            return 0
        cols = [
            "id", "account_id", "txn_date", "posted_date", "amount", "currency", "description",
            "merchant", "reference", "utr", "balance_after", "category", "raw_row", "source_file",
            "source_page", "is_duplicate", "duplicate_of", "dedup_reason",
        ]
        rows = [(
            t.id, t.account_id, t.txn_date.isoformat(),
            t.posted_date.isoformat() if t.posted_date else None,
            str(t.amount), t.currency, (t.description or "")[:2000], t.merchant, t.reference, t.utr,
            str(t.balance_after) if t.balance_after is not None else None,
            t.category, json.dumps(t.raw_row, default=str),
            t.source_file, t.source_page, int(t.is_duplicate), t.duplicate_of, t.dedup_reason,
        ) for t in txns]
        placeholders = ",".join("?" * len(cols))
        with self._conn() as c:
            c.execute("BEGIN")
            try:
                cur = c.executemany(
                    f"INSERT OR IGNORE INTO transactions({','.join(cols)}) VALUES ({placeholders})",
                    rows,
                )
                c.execute("COMMIT")
                return cur.rowcount
            except Exception:
                c.execute("ROLLBACK")
                raise

    def update_dedup(self, txn_id: str, *, is_duplicate: bool, duplicate_of: str | None, reason: str | None) -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE transactions SET is_duplicate = ?, duplicate_of = ?, dedup_reason = ? WHERE id = ?",
                (int(is_duplicate), duplicate_of, reason, txn_id),
            )

    def update_category(self, txn_id: str, category: str | None) -> None:
        with self._conn() as c:
            c.execute("UPDATE transactions SET category = ? WHERE id = ?", (category, txn_id))

    def list_transactions(
        self,
        *,
        account_id: str | None = None,
        include_duplicates: bool = True,
        start: date | None = None,
        end: date | None = None,
    ) -> list[dict]:
        where = []
        params: list = []
        if account_id:
            where.append("account_id = ?"); params.append(account_id)
        if not include_duplicates:
            where.append("is_duplicate = 0")
        if start:
            where.append("txn_date >= ?"); params.append(start.isoformat())
        if end:
            where.append("txn_date <= ?"); params.append(end.isoformat())
        sql = "SELECT * FROM transactions"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY txn_date, id"
        with self._conn() as c:
            cur = c.execute(sql, params)
            out = []
            for r in cur.fetchall():
                d = _row_to_dict(r)
                d["amount"] = Decimal(d["amount"])
                if d.get("balance_after"):
                    d["balance_after"] = Decimal(d["balance_after"])
                if d.get("raw_row"):
                    d["raw_row"] = json.loads(d["raw_row"])
                d["is_duplicate"] = bool(d["is_duplicate"])
                return_dt = d.get("txn_date")
                if return_dt:
                    d["txn_date"] = date.fromisoformat(return_dt)
                if d.get("posted_date"):
                    d["posted_date"] = date.fromisoformat(d["posted_date"])
                out.append(d)
            return out

    def record_statement(self, *, file_hash: str, filename: str, bank: str, last4: str | None, txn_count: int) -> bool:
        """Insert a statement upload record. Returns True if newly recorded, False if it already existed.

        Preserves the original `uploaded_at` and accumulates `txn_count` rather than overwriting,
        so re-uploading the same PDF is idempotent.
        """
        with self._conn() as c:
            c.execute("BEGIN")
            try:
                cur = c.execute("SELECT txn_count FROM uploaded_statements WHERE file_hash = ?", (file_hash,))
                existing = cur.fetchone()
                if existing is None:
                    c.execute(
                        "INSERT INTO uploaded_statements(file_hash, filename, bank, last4, txn_count) VALUES (?,?,?,?,?)",
                        (file_hash, filename, bank, last4, txn_count),
                    )
                    c.execute("COMMIT")
                    return True
                c.execute(
                    "UPDATE uploaded_statements SET txn_count = txn_count + ? WHERE file_hash = ?",
                    (txn_count, file_hash),
                )
                c.execute("COMMIT")
                return False
            except Exception:
                c.execute("ROLLBACK")
                raise

    def statement_exists(self, file_hash: str) -> bool:
        with self._conn() as c:
            cur = c.execute("SELECT 1 FROM uploaded_statements WHERE file_hash = ?", (file_hash,))
            return cur.fetchone() is not None

    def list_statements(self) -> list[dict]:
        with self._conn() as c:
            cur = c.execute("SELECT * FROM uploaded_statements ORDER BY uploaded_at DESC")
            return [_row_to_dict(r) for r in cur.fetchall()]
