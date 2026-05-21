"""Data and config integrity validators.

Used both as a CLI (`python -m ost.validation`) and from the Streamlit UI.

Two layers:
    * `validate_config(...)`   — checks pass.conf / user.conf for schema +
                                 cross-references (every account has a
                                 reachable password rule, etc).
    * `validate_data(...)`     — invariants on the SQLite DB: every duplicate
                                 points to a real primary; every transaction
                                 amount parses as Decimal; date sanity; etc.

Each validator returns a list of `Issue` records — empty list == clean.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .config_loader import PasswordRule, UserConf
from .db import Database


# ---------------------------------------------------------------------------
# Issue dataclass
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Issue:
    code: str          # short stable identifier, e.g. "DUP_ORPHAN"
    severity: str      # "error" | "warning" | "info"
    message: str
    context: dict | None = None

    def __str__(self) -> str:
        ctx = f" {json.dumps(self.context, default=str)}" if self.context else ""
        return f"[{self.severity.upper()}] {self.code}: {self.message}{ctx}"


# ---------------------------------------------------------------------------
# Config validation
# ---------------------------------------------------------------------------

_PAN_RX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_BANK_CODES = {
    "HDFC_BANK", "ICICI_BANK", "SBI_BANK", "AXIS_BANK", "KOTAK_BANK",
    "HDFC_CARD", "AXIS_CARD", "ICICI_CARD", "SBI_CARD", "GENERIC",
}


def validate_user_conf(user: UserConf) -> list[Issue]:
    issues: list[Issue] = []
    seen_ids: set[str] = set()
    for a in user.accounts:
        if a.id in seen_ids:
            issues.append(Issue("ACCOUNT_DUP_ID", "error",
                                f"Duplicate account id {a.id!r}", {"id": a.id}))
        seen_ids.add(a.id)
        if a.bank not in _BANK_CODES:
            issues.append(Issue("ACCOUNT_UNKNOWN_BANK", "warning",
                                f"Account {a.id!r} uses bank code {a.bank!r} which has no bundled parser.",
                                {"id": a.id, "bank": a.bank}))
        if a.type == "bank" and not a.account_number:
            issues.append(Issue("ACCOUNT_MISSING_NUMBER", "warning",
                                f"Bank account {a.id!r} has no account_number; self-transfer dedup will skip it.",
                                {"id": a.id}))
        if a.type == "card" and not a.card_number_last4:
            issues.append(Issue("CARD_MISSING_LAST4", "error",
                                f"Card account {a.id!r} has no card_number_last4.",
                                {"id": a.id}))
        if a.effective_last4 is None:
            issues.append(Issue("ACCOUNT_NO_LAST4", "warning",
                                f"Account {a.id!r} cannot be matched to statements by last4.",
                                {"id": a.id}))
    if user.profile.pan and not _PAN_RX.match(user.profile.pan):
        issues.append(Issue("PAN_BAD_FORMAT", "warning",
                            f"PAN {user.profile.pan!r} does not match the canonical 10-char shape.",
                            {"pan": user.profile.pan}))
    return issues


def validate_password_rules(
    rules: list[PasswordRule],
    user: UserConf,
) -> list[Issue]:
    issues: list[Issue] = []
    if not rules:
        issues.append(Issue("PASS_EMPTY", "warning",
                            "pass.conf has no password rules; encrypted PDFs will fail to unlock."))
        return issues

    has_default = any(r.default for r in rules)
    # warn if any account has no chance of resolving a password
    for a in user.accounts:
        last4 = a.effective_last4
        matched = any(
            (r.bank == a.bank and (r.last4 is None or r.last4 == last4)) or
            (r.bank is None and r.last4 == last4)
            for r in rules
        )
        if not matched and not has_default:
            issues.append(Issue("PASS_NO_RULE_FOR_ACCOUNT", "warning",
                                f"No password rule matches account {a.id!r} ({a.bank} ····{last4}).",
                                {"id": a.id, "bank": a.bank, "last4": last4}))

    # warn on placeholder-looking passwords
    placeholder = re.compile(r"REPLACE_WITH|EXAMPLE|CHANGEME", re.I)
    for i, r in enumerate(rules):
        for fld in (r.password, r.default):
            if fld and placeholder.search(fld):
                issues.append(Issue("PASS_PLACEHOLDER", "error",
                                    f"Password rule #{i} still has placeholder text — replace it.",
                                    {"rule_index": i}))
    return issues


# ---------------------------------------------------------------------------
# Data integrity validation
# ---------------------------------------------------------------------------

def validate_data(db: Database) -> list[Issue]:
    issues: list[Issue] = []
    with sqlite3.connect(db.path) as c:
        c.row_factory = sqlite3.Row

        # 1. Orphan dedup pointers
        cur = c.execute("""
            SELECT t.id, t.duplicate_of
            FROM transactions t
            LEFT JOIN transactions p ON p.id = t.duplicate_of
            WHERE t.is_duplicate = 1 AND t.duplicate_of IS NOT NULL AND p.id IS NULL
        """)
        for r in cur.fetchall():
            issues.append(Issue("DUP_ORPHAN", "error",
                                f"Transaction {r['id']} is_duplicate=1 but duplicate_of={r['duplicate_of']!r} doesn't exist.",
                                {"id": r["id"], "duplicate_of": r["duplicate_of"]}))

        # 2. Amount parses cleanly
        cur = c.execute("SELECT id, amount FROM transactions")
        for r in cur.fetchall():
            try:
                Decimal(r["amount"])
            except (InvalidOperation, TypeError):
                issues.append(Issue("BAD_AMOUNT", "error",
                                    f"Transaction {r['id']} has unparseable amount {r['amount']!r}.",
                                    {"id": r["id"], "amount": r["amount"]}))

        # 3. Date sanity
        today = date.today()
        cur = c.execute("SELECT id, txn_date FROM transactions")
        for r in cur.fetchall():
            try:
                d = date.fromisoformat(r["txn_date"])
            except ValueError:
                issues.append(Issue("BAD_DATE", "error",
                                    f"Transaction {r['id']} has invalid date {r['txn_date']!r}.",
                                    {"id": r["id"]}))
                continue
            if d.year < 2000:
                issues.append(Issue("DATE_TOO_OLD", "warning",
                                    f"Transaction {r['id']} dated {d} looks too old.",
                                    {"id": r["id"], "year": d.year}))
            if d > today:
                issues.append(Issue("DATE_FUTURE", "warning",
                                    f"Transaction {r['id']} dated {d} is in the future.",
                                    {"id": r["id"]}))

        # 4. raw_row parses as JSON
        cur = c.execute("SELECT id, raw_row FROM transactions LIMIT 5000")
        for r in cur.fetchall():
            try:
                json.loads(r["raw_row"])
            except json.JSONDecodeError:
                issues.append(Issue("BAD_RAW_ROW", "error",
                                    f"Transaction {r['id']} has invalid raw_row JSON.",
                                    {"id": r["id"]}))

        # 5. self-paradox: a row marked duplicate of itself
        cur = c.execute("SELECT id FROM transactions WHERE duplicate_of = id AND dedup_reason != 'internal_transfer'")
        for r in cur.fetchall():
            issues.append(Issue("DUP_SELF", "error",
                                f"Transaction {r['id']} duplicates itself with non-internal reason.",
                                {"id": r["id"]}))

        # 6. Account ids referenced but unknown — pure info
        cur = c.execute("SELECT DISTINCT account_id FROM transactions WHERE account_id LIKE 'unknown_%'")
        for r in cur.fetchall():
            issues.append(Issue("UNKNOWN_ACCOUNT", "info",
                                f"Statements landed under account id {r['account_id']!r}. "
                                "Add a matching entry in user.conf to give it a nickname.",
                                {"account_id": r["account_id"]}))

    return issues


# ---------------------------------------------------------------------------
# Convenience: run everything
# ---------------------------------------------------------------------------

def run_all_validations(
    *,
    user: UserConf,
    passwords: list[PasswordRule],
    db: Database | None = None,
) -> list[Issue]:
    issues = []
    issues.extend(validate_user_conf(user))
    issues.extend(validate_password_rules(passwords, user))
    if db is not None and db.path.exists():
        issues.extend(validate_data(db))
    return issues


def has_errors(issues: list[Issue]) -> bool:
    return any(i.severity == "error" for i in issues)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _main() -> int:
    import argparse

    from .config_loader import load_passwords, load_user_conf
    from .settings import Settings

    p = argparse.ArgumentParser(description="Validate Offline Statement Tracker configuration and data.")
    p.add_argument("--home", type=Path, default=None, help="Project home directory (defaults to $OST_HOME or cwd).")
    p.add_argument("--data-only", action="store_true", help="Only validate the SQLite DB, skip config checks.")
    args = p.parse_args()

    settings = Settings.load() if args.home is None else Settings(
        home=args.home.resolve(),
        db_path=args.home / "data" / "statements.db",
        pass_conf=args.home / "config" / "pass.conf",
        user_conf=args.home / "config" / "user.conf",
        categories_conf=args.home / "config" / "categories.yml",
    )

    issues: list[Issue] = []
    if not args.data_only:
        if not settings.user_conf.exists() or not settings.pass_conf.exists():
            print(f"Missing config files at {settings.home}/config/*. Aborting.")
            return 2
        user = load_user_conf(settings.user_conf)
        passwords = load_passwords(settings.pass_conf)
        issues.extend(validate_user_conf(user))
        issues.extend(validate_password_rules(passwords, user))

    if settings.db_path.exists():
        issues.extend(validate_data(Database(settings.db_path)))
    else:
        print(f"No database at {settings.db_path} (skipping data checks).")

    if not issues:
        print("✓ All checks passed.")
        return 0

    by_sev: dict[str, list[Issue]] = {"error": [], "warning": [], "info": []}
    for i in issues:
        by_sev.setdefault(i.severity, []).append(i)

    for sev in ("error", "warning", "info"):
        if by_sev.get(sev):
            print(f"\n{sev.upper()}S ({len(by_sev[sev])})")
            for i in by_sev[sev]:
                print(f"  · {i.code}: {i.message}")

    print(f"\nTotal: {len(by_sev.get('error', []))} errors, "
          f"{len(by_sev.get('warning', []))} warnings, "
          f"{len(by_sev.get('info', []))} info")
    return 1 if has_errors(issues) else 0


if __name__ == "__main__":
    raise SystemExit(_main())
