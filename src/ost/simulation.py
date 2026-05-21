"""Synthetic-data simulation harness.

Generates a year-plus of plausible Indian banking and credit-card transactions
across multiple user-owned accounts, runs them through the full pipeline
(persist → dedup → categorize → analytics → validate), and asserts that key
invariants hold.

Used both as a CLI (`python -m ost.simulation`) and a pytest test
(see tests/test_simulation.py).

The harness is deterministic when `seed` is fixed — useful for regression.
"""
from __future__ import annotations

import argparse
import random
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Iterable

from .analytics import (
    category_breakdown,
    monthly_spend,
    recurring_charges,
    top_merchants,
)
from .categorize import categorize, load_rules
from .config_loader import UserConf
from .db import Database
from .dedup import run_all as run_dedup
from .models import Account, Transaction, UserProfile
from .validation import has_errors, validate_data


# ---------------------------------------------------------------------------
# Synthetic-merchant catalog
# ---------------------------------------------------------------------------

@dataclass
class Merchant:
    name: str
    category: str
    typical_amount: tuple[int, int]    # (min, max) INR debit
    cadence: str = "occasional"        # "daily" | "weekly" | "monthly" | "occasional"


MERCHANTS: list[Merchant] = [
    Merchant("ZOMATO ORDER",              "Food & Dining", (180, 1100), "weekly"),
    Merchant("SWIGGY ORDER FOOD",         "Food & Dining", (220, 1300), "weekly"),
    Merchant("STARBUCKS COFFEE",          "Food & Dining", (250, 550),  "occasional"),
    Merchant("DOMINOS PIZZA",             "Food & Dining", (300, 900),  "occasional"),
    Merchant("UBER INDIA RIDE",           "Transport",     (150, 700),  "weekly"),
    Merchant("OLA CABS",                  "Transport",     (120, 800),  "occasional"),
    Merchant("IRCTC UTS",                 "Transport",     (40, 250),   "occasional"),
    Merchant("BPCL PETROL PUMP",          "Transport",     (1500, 4500),"monthly"),
    Merchant("BIGBASKET GROCERY",         "Groceries",     (900, 4500), "weekly"),
    Merchant("BLINKIT INSTANT",           "Groceries",     (180, 1800), "weekly"),
    Merchant("DMART RETAIL",              "Groceries",     (1500, 6000),"monthly"),
    Merchant("AMAZON RETAIL SVCS",        "Shopping",      (500, 7500), "weekly"),
    Merchant("FLIPKART INTERNET",         "Shopping",      (700, 9000), "occasional"),
    Merchant("MYNTRA APPAREL",            "Shopping",      (1200, 6500),"occasional"),
    Merchant("AIRTEL POSTPAID",           "Utilities",     (749, 749),  "monthly"),
    Merchant("JIO RECHARGE",              "Utilities",     (399, 599),  "monthly"),
    Merchant("BESCOM ELECTRICITY",        "Utilities",     (1800, 4200),"monthly"),
    Merchant("NETFLIX SUBSCRIPTION",      "Entertainment", (649, 649),  "monthly"),
    Merchant("SPOTIFY PREMIUM",           "Entertainment", (119, 119),  "monthly"),
    Merchant("BOOKMYSHOW PVR",            "Entertainment", (400, 1600), "occasional"),
    Merchant("APOLLO PHARMACY",           "Health & Pharmacy", (200, 1500),"occasional"),
    Merchant("PHARMEASY ORDER",           "Health & Pharmacy", (300, 2200),"occasional"),
    Merchant("ATM WDL HDFC",              "ATM",           (2000, 10000),"occasional"),
    Merchant("ATM CASH WDL",              "ATM",           (1000, 5000),"occasional"),
]


SALARY_AMOUNT = (75_000, 75_000)  # fixed for predictability
RENT_AMOUNT = (28_000, 28_000)


# ---------------------------------------------------------------------------
# Generators
# ---------------------------------------------------------------------------

def _utr() -> str:
    return "UTR" + "".join(random.choices("0123456789", k=12))


def _ref() -> str:
    prefix = random.choice(["UPI/", "IMPS/", "NEFT/", "POS/"])
    return prefix + "".join(random.choices("0123456789", k=10))


def _rand_amount(lo: int, hi: int) -> Decimal:
    """Return a Decimal between `lo` and `hi` rupees, with 2-decimal precision."""
    paise = random.randint(lo * 100, hi * 100)
    return (Decimal(paise) / 100).quantize(Decimal("0.01"))


def _emit(
    *,
    account: Account,
    when: date,
    description: str,
    amount: Decimal,    # signed
    source_file: str,
    reference: str | None = None,
    utr: str | None = None,
    balance: Decimal | None = None,
) -> Transaction:
    return Transaction.from_fields(
        account_id=account.id,
        txn_date=when,
        amount=amount,
        description=description,
        reference=reference,
        utr=utr,
        balance_after=balance,
        raw_row={"sim": True},
        source_file=source_file,
    )


def _walk_year(start: date, months: int) -> Iterable[date]:
    """Iterate every day from start over `months` months."""
    end = start + timedelta(days=int(months * 30.5))
    d = start
    while d < end:
        yield d
        d += timedelta(days=1)


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def synthesize(
    *,
    user: UserConf,
    months: int = 12,
    start: date | None = None,
    seed: int = 42,
) -> list[Transaction]:
    """Generate a deterministic stream of transactions for the user's accounts.

    Rules:
        * Salary credit on day 1 of each month into the first bank account.
        * Rent debit on day 2 of each month from the first bank account.
        * Spend per merchant follows its cadence with jitter.
        * Two self-transfers per month between the first 2 bank accounts.
        * Credit-card spend goes to the first card account; the card is paid
          off near month-end from the first bank account (an internal transfer).
    """
    random.seed(seed)
    if start is None:
        today = date.today()
        # Anchor on the 1st of the month, `months` months back.
        start = (today.replace(day=1) - timedelta(days=months * 31)).replace(day=1)

    bank_accounts = [a for a in user.accounts if a.type == "bank"]
    card_accounts = [a for a in user.accounts if a.type == "card"]
    if not bank_accounts:
        raise ValueError("Simulation needs at least one bank account in user.conf.")
    primary_bank = bank_accounts[0]
    second_bank = bank_accounts[1] if len(bank_accounts) > 1 else None
    primary_card = card_accounts[0] if card_accounts else None

    txns: list[Transaction] = []
    balances: dict[str, Decimal] = {a.id: Decimal("100000.00") for a in user.accounts}

    # Anchor monthly merchants on a deterministic day-of-month so subscriptions look like real ones.
    monthly_anchors: dict[str, int] = {
        m.name: random.randint(2, 27) for m in MERCHANTS if m.cadence == "monthly"
    }

    src_bank = f"SIM-{primary_bank.bank}-{primary_bank.effective_last4}.pdf"
    src_bank2 = f"SIM-{second_bank.bank}-{second_bank.effective_last4}.pdf" if second_bank else None
    src_card = f"SIM-{primary_card.bank}-{primary_card.card_number_last4}.pdf" if primary_card else None

    last_month: int | None = None
    for day in _walk_year(start, months):
        # Monthly events on the 1st and 2nd
        if day.day == 1 and last_month != day.month:
            amt = _rand_amount(*SALARY_AMOUNT)
            balances[primary_bank.id] += amt
            txns.append(_emit(
                account=primary_bank, when=day,
                description=f"NEFT CR-EMPLOYER PVT LTD-SALARY {day.strftime('%b')} {day.year}",
                amount=amt, reference=_ref(), utr=_utr(),
                balance=balances[primary_bank.id], source_file=src_bank,
            ))
            last_month = day.month
        if day.day == 2:
            amt = _rand_amount(*RENT_AMOUNT)
            balances[primary_bank.id] -= amt
            txns.append(_emit(
                account=primary_bank, when=day,
                description="IMPS-RENT TO LANDLORD NOBROKER",
                amount=-amt, reference=_ref(), utr=_utr(),
                balance=balances[primary_bank.id], source_file=src_bank,
            ))

        # Self-transfer on the 10th and 22nd (between 2 user bank accounts)
        if day.day in (10, 22) and second_bank is not None:
            amt = _rand_amount(5000, 8000)
            shared_utr = _utr()
            balances[primary_bank.id] -= amt
            balances[second_bank.id] += amt
            txns.append(_emit(
                account=primary_bank, when=day,
                description=f"IMPS TO SELF A/C {second_bank.account_number}",
                amount=-amt, reference=_ref(), utr=shared_utr,
                balance=balances[primary_bank.id], source_file=src_bank,
            ))
            txns.append(_emit(
                account=second_bank, when=day,
                description=f"IMPS FROM SELF A/C {primary_bank.account_number}",
                amount=amt, reference=_ref(), utr=shared_utr,
                balance=balances[second_bank.id], source_file=src_bank2,
            ))

        # Card payoff on the 28th — explicit internal transfer
        if day.day == 28 and primary_card is not None:
            # Pay last month's card spend (approximate as a fixed amount, keeps cash balance honest)
            card_spent = sum(
                (-t.amount for t in txns
                 if t.account_id == primary_card.id and t.txn_date.month == day.month and t.amount < 0),
                start=Decimal("0"),
            )
            if card_spent > 0:
                balances[primary_bank.id] -= card_spent
                balances[primary_card.id] += card_spent
                # Bank-side debit
                txns.append(_emit(
                    account=primary_bank, when=day,
                    description=f"CC PMT XX{primary_card.card_number_last4}",
                    amount=-card_spent, reference=_ref(), utr=_utr(),
                    balance=balances[primary_bank.id], source_file=src_bank,
                ))
                # Card-side credit
                txns.append(_emit(
                    account=primary_card, when=day,
                    description="PAYMENT RECEIVED THANK YOU",
                    amount=card_spent,
                    source_file=src_card,
                ))

        # Daily merchant spend
        for m in MERCHANTS:
            roll = random.random()
            fire = False
            if m.cadence == "daily":
                fire = roll < 0.7
            elif m.cadence == "weekly":
                fire = roll < 0.18
            elif m.cadence == "monthly":
                # Reliable subscription on its anchor day (small jitter to skip occasionally)
                fire = day.day == monthly_anchors.get(m.name) and roll < 0.96
            else:
                fire = roll < 0.04
            if not fire:
                continue

            # Decide bank vs card
            use_card = primary_card is not None and random.random() < 0.55 and m.category != "ATM"
            acct = primary_card if use_card else primary_bank
            src = src_card if use_card else src_bank
            amt = _rand_amount(*m.typical_amount)
            ref = _ref() if not use_card else None
            utr = _utr() if not use_card else None
            balances[acct.id] -= amt
            # Subscriptions have stable, clean names; everything else gets a per-txn suffix.
            if m.cadence == "monthly":
                desc = m.name
            else:
                desc = f"{m.name} {''.join(random.choices('ABCDEFGHJKLMNPQRSTUVWXYZ23456789', k=5))}"
            txns.append(_emit(
                account=acct, when=day,
                description=desc,
                amount=-amt, reference=ref, utr=utr,
                balance=balances[acct.id] if not use_card else None,
                source_file=src,
            ))

    return txns


# ---------------------------------------------------------------------------
# Invariant assertions
# ---------------------------------------------------------------------------

@dataclass
class SimulationReport:
    transactions: int
    months_covered: int
    dedup_flags: int
    duplicate_pct: float
    categorized_pct: float
    spend_total: Decimal
    credit_total: Decimal
    recurring_detected: int
    validation_issues: int
    validation_errors: int


def run(
    *,
    user: UserConf,
    db_path: Path,
    months: int = 12,
    seed: int = 42,
    categories_yml: Path | None = None,
) -> SimulationReport:
    db = Database(db_path)
    db.init_schema()

    txns = synthesize(user=user, months=months, seed=seed)

    if categories_yml and categories_yml.exists():
        rules = load_rules(categories_yml)
        txns = [t.model_copy(update={"category": categorize(t, rules)}) for t in txns]

    db.upsert_transactions(txns)

    decisions = run_dedup(txns, user=user)
    for d in decisions:
        db.update_dedup(
            d.duplicate_id,
            is_duplicate=(d.reason != "internal_transfer"),
            duplicate_of=d.primary_id if d.reason != "internal_transfer" else None,
            reason=d.reason,
        )

    # Read back active transactions for analytics
    rows = db.list_transactions(include_duplicates=False)
    active_txns = [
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

    months_seen = {(t.txn_date.year, t.txn_date.month) for t in active_txns}
    cb = category_breakdown(active_txns)
    spend = sum((t.amount for t in active_txns if t.amount < 0), start=Decimal("0"))
    credits = sum((t.amount for t in active_txns if t.amount > 0), start=Decimal("0"))
    rc = recurring_charges(active_txns, min_months=3)
    categorized = sum(1 for t in active_txns if t.category) / max(1, len(active_txns))
    issues = validate_data(db)

    report = SimulationReport(
        transactions=len(txns),
        months_covered=len(months_seen),
        dedup_flags=len(decisions),
        duplicate_pct=round(len(decisions) / max(1, len(txns)) * 100, 2),
        categorized_pct=round(categorized * 100, 1),
        spend_total=spend,
        credit_total=credits,
        recurring_detected=len(rc),
        validation_issues=len(issues),
        validation_errors=sum(1 for i in issues if i.severity == "error"),
    )
    return report


def assert_invariants(report: SimulationReport, *, months: int) -> list[str]:
    """Return a list of failed-invariant strings (empty == all pass)."""
    failures: list[str] = []
    if report.transactions < months * 30:
        failures.append(f"too few transactions: {report.transactions} < {months * 30}")
    if report.months_covered < months - 1:
        failures.append(f"months_covered={report.months_covered} < {months - 1}")
    if report.validation_errors > 0:
        failures.append(f"{report.validation_errors} validation errors in DB")
    if report.credit_total <= 0:
        failures.append("no credits detected — salary stream broken")
    if report.spend_total >= 0:
        failures.append("no debits detected — spend stream broken")
    if report.dedup_flags == 0:
        failures.append("dedup found nothing — self-transfers should be caught")
    if report.recurring_detected == 0 and months >= 3:
        failures.append("recurring subscriptions not detected over 3+ months")
    if report.categorized_pct < 50.0:
        failures.append(f"only {report.categorized_pct}% categorized; rules drift?")
    return failures


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _main() -> int:
    p = argparse.ArgumentParser(description="Run a deterministic simulation of the full pipeline.")
    p.add_argument("--months", type=int, default=12)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--db", type=Path, default=Path("data") / "simulation.db")
    p.add_argument("--keep", action="store_true", help="Keep the simulation DB after the run.")
    args = p.parse_args()

    if args.db.exists():
        args.db.unlink()

    user = UserConf(
        profile=UserProfile(full_name="Simulated Doe"),
        accounts=[
            Account(id="sim_hdfc_main", type="bank", bank="HDFC_BANK",
                    account_number="50100099999999", last4="9999",
                    nickname="HDFC Savings (sim)"),
            Account(id="sim_icici_main", type="bank", bank="ICICI_BANK",
                    account_number="001234567890", last4="7890",
                    nickname="ICICI Savings (sim)"),
            Account(id="sim_hdfc_cc", type="card", bank="HDFC_CARD",
                    card_number_last4="5678",
                    nickname="HDFC Regalia (sim)"),
        ],
    )

    cats = Path("config") / "categories.yml"
    report = run(
        user=user,
        db_path=args.db,
        months=args.months,
        seed=args.seed,
        categories_yml=cats if cats.exists() else None,
    )

    print("=" * 72)
    print(" SIMULATION REPORT")
    print("=" * 72)
    for k, v in report.__dict__.items():
        print(f"  {k:<22} {v}")
    print()

    failures = assert_invariants(report, months=args.months)
    if failures:
        print("✗ INVARIANT FAILURES")
        for f in failures:
            print(f"  - {f}")
        rc = 1
    else:
        print("✓ All invariants satisfied.")
        rc = 0

    if not args.keep and args.db.exists():
        args.db.unlink()

    return rc


if __name__ == "__main__":
    raise SystemExit(_main())
