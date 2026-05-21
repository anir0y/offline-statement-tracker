# Offline Statement Tracker — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local-only financial tracker that ingests password-protected bank/credit-card PDF statements, deduplicates self-transfers, and surfaces spend insights through an interactive dashboard with an LLM chat assistant.

**Architecture:** A Python + Streamlit single-process app. Statements are uploaded through the UI, passwords resolved from `pass.conf`, parsed into a normalized `Transaction` schema, persisted to SQLite, deduplicated against user-owned accounts declared in `user.conf`, and queried by analytics + a pluggable LLM provider (Gemini / Ollama / Claude / Codex) for chat insights.

**Tech Stack:**
- Python 3.11+
- PDF: `pikepdf` (password unlock), `pdfplumber` (text/table extraction)
- Data: `pandas`, `sqlite3` (stdlib), `pydantic` (models + config validation)
- Config: YAML via `PyYAML`
- UI: `streamlit`, `plotly` (charts)
- LLM SDKs: `google-generativeai` (Gemini), `anthropic` (Claude), `openai` (Codex/OpenAI-compatible), `httpx` (Ollama via local HTTP)
- Tests: `pytest`, `pytest-mock`
- Tooling: `ruff` (lint + format)

---

## Assumptions (Surface Now — Correct Before Execution)

1. **Local-only / single-user.** No multi-tenant auth. Everything runs on the user's machine.
2. **Indian banking conventions.** Statements include UTR/RRN identifiers; amounts in INR. The schema accepts any currency string, but heuristics target IN banks first (HDFC, ICICI, SBI, Axis, Kotak).
3. **Indian banks first.** Bundled parsers: HDFC Bank, ICICI Bank, SBI savings, HDFC Credit Card, Axis Credit Card. Anything else flows through a **generic LLM-assisted parser** (uses the configured LLM to convert raw text → JSON rows).
4. **PDFs only** for v1 (no CSV/XLS ingestion). Easy to add later behind the same `Parser` interface.
5. **Local SQLite** at `data/statements.db`. No external DB.
6. **No background workers.** All ingestion is synchronous during upload; large statements get a progress indicator.
7. **Secrets stay local.** `pass.conf` and `user.conf` are git-ignored, never sent to any LLM. The LLM only sees redacted/aggregate transaction views unless the user opts in per-chat.
8. **Categorization** uses a rules file (`config/categories.yml`) — keyword → category. LLM is *optional* for fuzzy categorization in v1.5.

→ Reject any of these now and the relevant tasks get rewritten.

---

## File Structure

```
offline_statement_tracker/
├── agenda.md
├── README.md
├── requirements.txt
├── .gitignore
├── pyproject.toml                  # ruff config + project metadata
├── config/
│   ├── pass.conf.example           # YAML template
│   ├── user.conf.example           # YAML template
│   └── categories.yml              # keyword → category rules
├── data/                           # gitignored
│   └── .gitkeep
├── src/
│   ├── ost/                        # package: offline statement tracker
│   │   ├── __init__.py
│   │   ├── app.py                  # Streamlit entry
│   │   ├── settings.py             # paths, env, runtime config
│   │   ├── config_loader.py        # load + validate pass.conf, user.conf
│   │   ├── models.py               # pydantic models: Transaction, Account, ...
│   │   ├── db.py                   # schema + CRUD
│   │   ├── pdf_utils.py            # unlock + extract
│   │   ├── parsers/
│   │   │   ├── __init__.py
│   │   │   ├── base.py             # Parser ABC
│   │   │   ├── registry.py         # detect bank/card → return parser
│   │   │   ├── hdfc_bank.py
│   │   │   ├── icici_bank.py
│   │   │   ├── sbi_bank.py
│   │   │   ├── axis_bank.py
│   │   │   ├── kotak_bank.py
│   │   │   ├── hdfc_card.py
│   │   │   ├── axis_card.py
│   │   │   └── generic_llm.py
│   │   ├── dedup.py                # self-transfer detection
│   │   ├── categorize.py           # rule-based categorization
│   │   ├── analytics.py            # spend aggregations
│   │   ├── llm/
│   │   │   ├── __init__.py
│   │   │   ├── base.py             # LLMProvider ABC
│   │   │   ├── gemini.py
│   │   │   ├── ollama.py
│   │   │   ├── claude.py
│   │   │   ├── codex.py
│   │   │   └── factory.py
│   │   └── ui/
│   │       ├── upload.py
│   │       ├── dashboard.py
│   │       ├── transactions_view.py
│   │       └── chat.py
└── tests/
    ├── conftest.py
    ├── fixtures/
    │   ├── pass.conf.test.yml
    │   ├── user.conf.test.yml
    │   └── pdfs/                   # tiny synthetic PDFs for parser tests
    ├── test_config_loader.py
    ├── test_pdf_utils.py
    ├── test_registry.py
    ├── test_parsers_hdfc_bank.py
    ├── test_parsers_icici_bank.py
    ├── test_parsers_hdfc_card.py
    ├── test_dedup.py
    ├── test_categorize.py
    ├── test_analytics.py
    └── test_llm_factory.py
```

---

## Config File Shapes (locked here so all tasks share one source of truth)

**`config/pass.conf.example`** (YAML)
```yaml
# Map a (bank, last4) tuple to a PDF password.
# Match precedence: exact (bank + last4) > bank-only > last4-only > default.
passwords:
  - bank: HDFC_BANK
    last4: "1234"
    password: "PASS1234"
  - bank: HDFC_CARD
    last4: "5678"
    password: "Hdfc@5678"
  - bank: ICICI_BANK
    password: "icici-default"            # bank-wide fallback
  - last4: "9999"
    password: "any-bank-9999"            # last4-only fallback
  - default: "global-fallback-pwd"       # absolute last resort
```

**`config/user.conf.example`** (YAML)
```yaml
user:
  full_name: "Jane Doe"
  dob: "1990-01-15"
  pan: "ABCDE1234F"        # optional, never sent to LLM
  mobile: "+919999999999"
accounts:
  - id: hdfc_sb_main
    type: bank
    bank: HDFC_BANK
    account_number: "50100123456789"
    last4: "6789"
    name_on_account: "JANE DOE"
    nickname: "HDFC Savings"
  - id: icici_sb
    type: bank
    bank: ICICI_BANK
    account_number: "001234567890"
    last4: "7890"
    name_on_account: "JANE DOE"
  - id: hdfc_cc_regalia
    type: card
    bank: HDFC_CARD
    card_number_last4: "5678"
    nickname: "HDFC Regalia"
```

**Bank codes** (canonical, used everywhere): `HDFC_BANK`, `ICICI_BANK`, `SBI_BANK`, `AXIS_BANK`, `KOTAK_BANK`, `HDFC_CARD`, `AXIS_CARD`, `ICICI_CARD`, `SBI_CARD`, `GENERIC`.

---

## Transaction Schema (locked)

```python
class Transaction(BaseModel):
    id: str                       # sha256(account_id + txn_date + amount + ref_no + description) [16 hex]
    account_id: str               # FK → user.conf accounts.id, or "unknown_<bank>_<last4>"
    txn_date: date
    posted_date: date | None
    amount: Decimal               # signed: debit negative, credit positive
    currency: str = "INR"
    description: str
    merchant: str | None
    reference: str | None         # UTR / RRN / chq no / txn id (raw)
    utr: str | None               # extracted UTR if recognizable
    balance_after: Decimal | None # bank only
    category: str | None
    raw_row: dict                 # original parsed row for debug
    source_file: str              # filename hash, not full path
    source_page: int | None
    is_duplicate: bool = False
    duplicate_of: str | None      # peer txn id
    dedup_reason: str | None      # "self_transfer_time_amount" | "same_utr" | "internal_transfer"
```

---

## Execution Order

Phases must complete in order. Within a phase, tasks may parallelize if marked `[parallel-safe]`.

- **Phase 0:** Bootstrap (Tasks 1–2)
- **Phase 1:** Config + persistence (Tasks 3–5)
- **Phase 2:** PDF unlock + bank/card detection (Tasks 6–8)
- **Phase 3:** Bank statement parsers (Tasks 9–12)
- **Phase 4:** Credit card statement parsers (Tasks 13–14)
- **Phase 5:** Generic LLM-assisted parser (Task 15)
- **Phase 6:** Deduplication (Tasks 16–18)
- **Phase 7:** Categorization + analytics (Tasks 19–20)
- **Phase 8:** LLM provider layer (Tasks 21–23)
- **Phase 9:** Streamlit UI (Tasks 24–27)
- **Phase 10:** Docs + smoke test (Tasks 28–29)

Codex (via `codex:rescue` / `codex:codex-rescue`) handles **Tasks 9–14** in parallel (parsers per bank are independent), while I drive the orchestration tasks (config, dedup, analytics, UI) and review Codex output.

---

## Phase 0 — Bootstrap

### Task 1: Repo scaffolding

**Files:**
- Create: `requirements.txt`, `pyproject.toml`, `.gitignore`, `README.md`, `src/ost/__init__.py`, `tests/conftest.py`, `data/.gitkeep`

- [ ] **Step 1: Write `.gitignore`**

```
.venv/
__pycache__/
*.pyc
.pytest_cache/
.ruff_cache/
data/*.db
data/*.db-journal
config/pass.conf
config/user.conf
.env
.DS_Store
```

- [ ] **Step 2: Write `requirements.txt`**

```
pikepdf>=8.0
pdfplumber>=0.10
pandas>=2.2
pydantic>=2.6
PyYAML>=6.0
streamlit>=1.32
plotly>=5.20
httpx>=0.27
google-generativeai>=0.5
anthropic>=0.25
openai>=1.30
pytest>=8.0
pytest-mock>=3.12
ruff>=0.4
```

- [ ] **Step 3: Write `pyproject.toml`**

```toml
[project]
name = "offline-statement-tracker"
version = "0.1.0"
requires-python = ">=3.11"

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers"
```

- [ ] **Step 4: Empty package init**

`src/ost/__init__.py`:
```python
__version__ = "0.1.0"
```

- [ ] **Step 5: Verify install**

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
pytest --collect-only
```

Expected: `pytest` reports `collected 0 items` (no errors).

- [ ] **Step 6: Commit**

```bash
git init
git add .gitignore requirements.txt pyproject.toml src/ost/__init__.py tests/conftest.py data/.gitkeep
git commit -m "chore: scaffold project structure"
```

---

### Task 2: Settings module

**Files:**
- Create: `src/ost/settings.py`, `tests/test_settings.py`

- [ ] **Step 1: Write the failing test**

`tests/test_settings.py`:
```python
from pathlib import Path
from ost.settings import Settings

def test_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("OST_HOME", str(tmp_path))
    s = Settings.load()
    assert s.home == tmp_path
    assert s.db_path == tmp_path / "data" / "statements.db"
    assert s.pass_conf == tmp_path / "config" / "pass.conf"
    assert s.user_conf == tmp_path / "config" / "user.conf"
```

- [ ] **Step 2: Run, see it fail.** `pytest tests/test_settings.py -v` → ModuleNotFoundError.

- [ ] **Step 3: Implement `src/ost/settings.py`**

```python
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    home: Path
    db_path: Path
    pass_conf: Path
    user_conf: Path
    categories_conf: Path

    @classmethod
    def load(cls) -> "Settings":
        home = Path(os.environ.get("OST_HOME", Path.cwd())).resolve()
        return cls(
            home=home,
            db_path=home / "data" / "statements.db",
            pass_conf=home / "config" / "pass.conf",
            user_conf=home / "config" / "user.conf",
            categories_conf=home / "config" / "categories.yml",
        )
```

- [ ] **Step 4: Run, see it pass.** `pytest tests/test_settings.py -v` → PASS.
- [ ] **Step 5: Commit.**

---

## Phase 1 — Config + Persistence

### Task 3: Pydantic models

**Files:**
- Create: `src/ost/models.py`, `tests/test_models.py`

- [ ] **Step 1: Write failing test for Transaction id stability**

```python
from datetime import date
from decimal import Decimal
from ost.models import Transaction

def _txn(**overrides):
    base = dict(
        account_id="hdfc_sb_main",
        txn_date=date(2025, 1, 15),
        amount=Decimal("-1234.56"),
        description="UPI/abc/xyz",
        reference="UTR123456",
        source_file="abc.pdf",
        raw_row={},
    )
    base.update(overrides)
    return Transaction.from_fields(**base)

def test_id_is_deterministic():
    assert _txn().id == _txn().id

def test_id_changes_with_amount():
    assert _txn().id != _txn(amount=Decimal("-1234.57")).id
```

- [ ] **Step 2: Run, see it fail.**

- [ ] **Step 3: Implement `models.py`**

```python
from __future__ import annotations
import hashlib
from datetime import date
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict


class Account(BaseModel):
    id: str
    type: Literal["bank", "card"]
    bank: str
    account_number: str | None = None
    card_number_last4: str | None = None
    last4: str | None = None
    name_on_account: str | None = None
    nickname: str | None = None


class UserProfile(BaseModel):
    full_name: str
    dob: date | None = None
    pan: str | None = None
    mobile: str | None = None


class Transaction(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    id: str
    account_id: str
    txn_date: date
    posted_date: date | None = None
    amount: Decimal
    currency: str = "INR"
    description: str
    merchant: str | None = None
    reference: str | None = None
    utr: str | None = None
    balance_after: Decimal | None = None
    category: str | None = None
    raw_row: dict = Field(default_factory=dict)
    source_file: str
    source_page: int | None = None
    is_duplicate: bool = False
    duplicate_of: str | None = None
    dedup_reason: str | None = None

    @classmethod
    def from_fields(cls, **kwargs) -> "Transaction":
        seed = f"{kwargs['account_id']}|{kwargs['txn_date']}|{kwargs['amount']}|{kwargs.get('reference','')}|{kwargs['description']}"
        kwargs["id"] = hashlib.sha256(seed.encode()).hexdigest()[:16]
        return cls(**kwargs)
```

- [ ] **Step 4: Run, see it pass.**
- [ ] **Step 5: Commit.**

---

### Task 4: Config loader (`pass.conf` + `user.conf`)

**Files:**
- Create: `src/ost/config_loader.py`, `tests/test_config_loader.py`, `tests/fixtures/pass.conf.test.yml`, `tests/fixtures/user.conf.test.yml`

- [ ] **Step 1: Write fixtures**

`tests/fixtures/pass.conf.test.yml`:
```yaml
passwords:
  - bank: HDFC_BANK
    last4: "1234"
    password: "EXACT"
  - bank: HDFC_BANK
    password: "BANK_ONLY"
  - last4: "9999"
    password: "LAST4_ONLY"
  - default: "DEFAULT"
```

`tests/fixtures/user.conf.test.yml`:
```yaml
user:
  full_name: "Jane Doe"
  dob: "1990-01-15"
accounts:
  - id: hdfc_main
    type: bank
    bank: HDFC_BANK
    account_number: "50100000001234"
    last4: "1234"
  - id: hdfc_cc
    type: card
    bank: HDFC_CARD
    card_number_last4: "5678"
```

- [ ] **Step 2: Write failing tests**

```python
from pathlib import Path
from ost.config_loader import load_passwords, resolve_password, load_user_conf

FIX = Path(__file__).parent / "fixtures"

def test_password_precedence():
    pwds = load_passwords(FIX / "pass.conf.test.yml")
    assert resolve_password(pwds, bank="HDFC_BANK", last4="1234") == "EXACT"
    assert resolve_password(pwds, bank="HDFC_BANK", last4="5678") == "BANK_ONLY"
    assert resolve_password(pwds, bank="ICICI_BANK", last4="9999") == "LAST4_ONLY"
    assert resolve_password(pwds, bank="SBI_BANK", last4="0000") == "DEFAULT"

def test_user_conf_indices():
    uc = load_user_conf(FIX / "user.conf.test.yml")
    assert uc.find_account(bank="HDFC_BANK", last4="1234").id == "hdfc_main"
    assert uc.find_account(bank="HDFC_CARD", last4="5678").id == "hdfc_cc"
    assert uc.find_account(bank="UNKNOWN", last4="0000") is None
    assert "50100000001234" in uc.internal_account_numbers
```

- [ ] **Step 3: Implement**

```python
import yaml
from dataclasses import dataclass, field
from pathlib import Path
from .models import Account, UserProfile


@dataclass(frozen=True)
class PasswordRule:
    bank: str | None
    last4: str | None
    password: str | None
    default: str | None = None


def load_passwords(path: Path) -> list[PasswordRule]:
    data = yaml.safe_load(path.read_text())
    out: list[PasswordRule] = []
    for row in data.get("passwords", []):
        out.append(PasswordRule(
            bank=row.get("bank"),
            last4=str(row["last4"]) if row.get("last4") is not None else None,
            password=row.get("password"),
            default=row.get("default"),
        ))
    return out


def resolve_password(rules: list[PasswordRule], *, bank: str, last4: str | None) -> str | None:
    for tier in ("exact", "bank_only", "last4_only", "default"):
        for r in rules:
            if tier == "exact" and r.bank == bank and r.last4 == last4 and r.password:
                return r.password
            if tier == "bank_only" and r.bank == bank and r.last4 is None and r.password:
                return r.password
            if tier == "last4_only" and r.bank is None and r.last4 == last4 and r.password:
                return r.password
            if tier == "default" and r.default:
                return r.default
    return None


@dataclass
class UserConf:
    profile: UserProfile
    accounts: list[Account] = field(default_factory=list)

    @property
    def internal_account_numbers(self) -> set[str]:
        return {a.account_number for a in self.accounts if a.account_number}

    def find_account(self, *, bank: str, last4: str | None) -> Account | None:
        for a in self.accounts:
            if a.bank != bank:
                continue
            a_last4 = a.last4 or a.card_number_last4 or (a.account_number[-4:] if a.account_number else None)
            if last4 and a_last4 == last4:
                return a
        return None


def load_user_conf(path: Path) -> UserConf:
    data = yaml.safe_load(path.read_text())
    return UserConf(
        profile=UserProfile(**data["user"]),
        accounts=[Account(**a) for a in data.get("accounts", [])],
    )
```

- [ ] **Step 4: Run, see it pass.**
- [ ] **Step 5: Commit.**

---

### Task 5: SQLite schema + CRUD

**Files:**
- Create: `src/ost/db.py`, `tests/test_db.py`

- [ ] **Step 1: Write failing test**

```python
from datetime import date
from decimal import Decimal
from ost.db import Database
from ost.models import Transaction

def test_insert_and_query(tmp_path):
    db = Database(tmp_path / "t.db")
    db.init_schema()
    t = Transaction.from_fields(
        account_id="a", txn_date=date(2025, 1, 1), amount=Decimal("-100"),
        description="x", reference="UTR1", source_file="f.pdf", raw_row={}
    )
    inserted = db.upsert_transactions([t])
    assert inserted == 1
    again = db.upsert_transactions([t])  # idempotent on PK
    assert again == 0
    rows = db.list_transactions(account_id="a")
    assert len(rows) == 1
```

- [ ] **Step 2: Implement**

```python
import json
import sqlite3
from decimal import Decimal
from pathlib import Path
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


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def init_schema(self) -> None:
        with self._conn() as c:
            c.executescript(SCHEMA)

    def upsert_transactions(self, txns: list[Transaction]) -> int:
        if not txns:
            return 0
        cols = ["id","account_id","txn_date","posted_date","amount","currency","description",
                "merchant","reference","utr","balance_after","category","raw_row","source_file",
                "source_page","is_duplicate","duplicate_of","dedup_reason"]
        rows = [(
            t.id, t.account_id, t.txn_date.isoformat(),
            t.posted_date.isoformat() if t.posted_date else None,
            str(t.amount), t.currency, t.description, t.merchant, t.reference, t.utr,
            str(t.balance_after) if t.balance_after is not None else None,
            t.category, json.dumps(t.raw_row, default=str),
            t.source_file, t.source_page, int(t.is_duplicate), t.duplicate_of, t.dedup_reason,
        ) for t in txns]
        placeholders = ",".join("?" * len(cols))
        with self._conn() as c:
            cur = c.executemany(
                f"INSERT OR IGNORE INTO transactions({','.join(cols)}) VALUES ({placeholders})",
                rows,
            )
            return cur.rowcount

    def list_transactions(self, *, account_id: str | None = None) -> list[dict]:
        with self._conn() as c:
            if account_id:
                cur = c.execute("SELECT * FROM transactions WHERE account_id = ? ORDER BY txn_date", (account_id,))
            else:
                cur = c.execute("SELECT * FROM transactions ORDER BY txn_date")
            return [dict(r) for r in cur.fetchall()]
```

- [ ] **Step 3: Run, see it pass.**
- [ ] **Step 4: Commit.**

---

## Phase 2 — PDF Unlock + Detection

### Task 6: `pdf_utils.unlock_and_extract`

**Files:**
- Create: `src/ost/pdf_utils.py`, `tests/test_pdf_utils.py`, `tests/fixtures/pdfs/sample_protected.pdf`

- [ ] **Step 1: Generate fixture PDF**

Run once (interactive helper, not part of tests):
```python
# tests/fixtures/make_sample.py — run manually; commits the resulting pdf.
import pikepdf
from reportlab.pdfgen import canvas
from io import BytesIO
buf = BytesIO()
c = canvas.Canvas(buf); c.drawString(100, 750, "HDFC BANK Statement A/C 50100123456789"); c.save()
pdf = pikepdf.Pdf.open(BytesIO(buf.getvalue()))
pdf.save("tests/fixtures/pdfs/sample_protected.pdf",
         encryption=pikepdf.Encryption(owner="own", user="testpass", R=4))
```

> Note: add `reportlab` to a `requirements-dev.txt` (not production deps).

- [ ] **Step 2: Failing test**

```python
from pathlib import Path
from ost.pdf_utils import unlock_and_extract, WrongPasswordError

FIX = Path(__file__).parent / "fixtures" / "pdfs"

def test_unlock_ok():
    pages = unlock_and_extract(FIX / "sample_protected.pdf", password="testpass")
    assert any("HDFC BANK" in p for p in pages)

def test_wrong_password_raises():
    import pytest
    with pytest.raises(WrongPasswordError):
        unlock_and_extract(FIX / "sample_protected.pdf", password="nope")
```

- [ ] **Step 3: Implement**

```python
from pathlib import Path
from io import BytesIO
import pikepdf
import pdfplumber


class WrongPasswordError(Exception):
    pass


def unlock_and_extract(path: Path, *, password: str | None) -> list[str]:
    try:
        pdf = pikepdf.Pdf.open(path, password=password or "")
    except pikepdf.PasswordError as e:
        raise WrongPasswordError(str(e)) from e
    buf = BytesIO()
    pdf.save(buf)
    buf.seek(0)
    pages: list[str] = []
    with pdfplumber.open(buf) as doc:
        for page in doc.pages:
            pages.append(page.extract_text() or "")
    return pages
```

- [ ] **Step 4: Run, see it pass.**
- [ ] **Step 5: Commit (including the generated PDF fixture).**

---

### Task 7: Bank/card detection registry

**Files:**
- Create: `src/ost/parsers/registry.py`, `src/ost/parsers/base.py`, `tests/test_registry.py`

- [ ] **Step 1: Failing test**

```python
from ost.parsers.registry import detect_bank

def test_detect_hdfc_bank():
    text = "HDFC BANK STATEMENT\nA/c No: 50100123456789"
    bank, last4 = detect_bank(text)
    assert bank == "HDFC_BANK"
    assert last4 == "6789"

def test_detect_hdfc_card():
    text = "HDFC Bank Credit Card Statement\nCard ending 5678"
    bank, last4 = detect_bank(text)
    assert bank == "HDFC_CARD"
    assert last4 == "5678"

def test_detect_unknown_returns_generic():
    text = "Mystery Co.\nAccount 1234567890"
    bank, last4 = detect_bank(text)
    assert bank == "GENERIC"
    assert last4 == "7890"
```

- [ ] **Step 2: Implement `base.py`**

```python
from __future__ import annotations
from abc import ABC, abstractmethod
from pathlib import Path
from ..models import Transaction, Account


class Parser(ABC):
    bank_code: str

    @abstractmethod
    def parse(self, pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]:
        ...
```

- [ ] **Step 3: Implement `registry.py`**

```python
import re
from typing import Callable
from .base import Parser

DETECTORS: list[tuple[str, list[re.Pattern]]] = [
    ("HDFC_CARD", [re.compile(r"HDFC.*Credit Card", re.I), re.compile(r"Card\s+ending\s+(\d{4})", re.I)]),
    ("AXIS_CARD", [re.compile(r"Axis.*Credit Card", re.I)]),
    ("ICICI_CARD", [re.compile(r"ICICI.*Credit Card", re.I)]),
    ("SBI_CARD", [re.compile(r"SBI\s*Card", re.I)]),
    ("HDFC_BANK", [re.compile(r"HDFC\s+BANK", re.I)]),
    ("ICICI_BANK", [re.compile(r"ICICI\s+BANK", re.I)]),
    ("SBI_BANK", [re.compile(r"State Bank of India|SBIN", re.I)]),
    ("AXIS_BANK", [re.compile(r"AXIS\s+BANK", re.I)]),
    ("KOTAK_BANK", [re.compile(r"KOTAK", re.I)]),
]

ACCOUNT_RX = re.compile(r"(?:A/?c|Account)\s*(?:No\.?|Number)?\s*[:#]?\s*([X*\d]{6,})", re.I)
CARD_END_RX = re.compile(r"(?:Card\s+(?:no\.?|number)?\s+(?:ending|XXXX)\s*[-: ]*)(\d{4})", re.I)


def detect_bank(text: str) -> tuple[str, str | None]:
    last4: str | None = None
    bank = "GENERIC"
    for code, patterns in DETECTORS:
        if any(p.search(text) for p in patterns):
            bank = code
            break
    if "CARD" in bank:
        m = CARD_END_RX.search(text)
        if m:
            last4 = m.group(1)
    if not last4:
        m = ACCOUNT_RX.search(text)
        if m:
            digits = re.sub(r"\D", "", m.group(1))
            if len(digits) >= 4:
                last4 = digits[-4:]
    return bank, last4


PARSERS: dict[str, Callable[[], Parser]] = {}


def register(code: str):
    def deco(cls):
        PARSERS[code] = cls
        return cls
    return deco


def get_parser(code: str) -> Parser:
    if code in PARSERS:
        return PARSERS[code]()
    from .generic_llm import GenericLLMParser
    return GenericLLMParser()
```

- [ ] **Step 4: Run, see it pass. Commit.**

---

### Task 8: Statement ingestion orchestrator

**Files:**
- Create: `src/ost/ingest.py`, `tests/test_ingest.py`

- [ ] **Step 1: Failing test (uses mocked unlock + a stub parser).**

```python
from pathlib import Path
from datetime import date
from decimal import Decimal
from ost.ingest import ingest_pdf
from ost.config_loader import UserConf, PasswordRule
from ost.models import UserProfile

def test_ingest_routes_to_parser(monkeypatch, tmp_path):
    monkeypatch.setattr("ost.ingest.unlock_and_extract", lambda p, password: ["HDFC BANK STATEMENT A/c 50100000001234"])
    captured = {}
    class StubParser:
        bank_code = "HDFC_BANK"
        def parse(self, pages, *, account, source_file):
            captured["called"] = True
            return []
    monkeypatch.setattr("ost.ingest.get_parser", lambda code: StubParser())
    pdf = tmp_path / "stub.pdf"; pdf.write_bytes(b"fake")
    user = UserConf(profile=UserProfile(full_name="J"), accounts=[])
    pwds = [PasswordRule(bank="HDFC_BANK", last4=None, password="pw")]
    result = ingest_pdf(pdf, passwords=pwds, user=user)
    assert captured["called"]
    assert result.bank == "HDFC_BANK"
```

- [ ] **Step 2: Implement**

```python
from dataclasses import dataclass
from pathlib import Path
from .pdf_utils import unlock_and_extract, WrongPasswordError
from .parsers.registry import detect_bank, get_parser
from .config_loader import UserConf, PasswordRule, resolve_password
from .models import Transaction


@dataclass
class IngestResult:
    bank: str
    last4: str | None
    transactions: list[Transaction]
    used_password: bool


def ingest_pdf(path: Path, *, passwords: list[PasswordRule], user: UserConf) -> IngestResult:
    # First peek without password to detect on the cover text if unprotected,
    # else we iterate candidate passwords by bank guess heuristic.
    bank, last4, pages, used_pwd = "GENERIC", None, None, False
    try:
        pages = unlock_and_extract(path, password=None)
        bank, last4 = detect_bank("\n".join(pages))
    except WrongPasswordError:
        # Try every password by tier until one unlocks.
        for r in passwords:
            try:
                pages = unlock_and_extract(path, password=r.password or r.default)
                used_pwd = True
                break
            except WrongPasswordError:
                continue
        if pages is None:
            raise
        bank, last4 = detect_bank("\n".join(pages))
        # If we now know bank+last4, see if a more specific password exists.
        better = resolve_password(passwords, bank=bank, last4=last4)
        if better and (r.password != better):
            pages = unlock_and_extract(path, password=better)
    account = user.find_account(bank=bank, last4=last4)
    parser = get_parser(bank)
    txns = parser.parse(pages, account=account, source_file=path.name)
    return IngestResult(bank=bank, last4=last4, transactions=txns, used_password=used_pwd)
```

- [ ] **Step 3: Run, see it pass. Commit.**

---

## Phase 3 — Bank Statement Parsers

Each parser follows the same shape:
1. Match header → confirm it's the right bank.
2. Locate the transactions table by header row keywords (`Date`, `Narration`, `Debit`, `Credit`, `Balance` etc).
3. Iterate rows, normalize into `Transaction.from_fields(...)`.
4. Extract UTR from narration if present (regex `UTR[:\s/-]*([A-Z0-9]{10,22})`).
5. Set sign convention: debit → negative, credit → positive.

### Task 9: HDFC Bank parser  `[parallel-safe → delegate to codex]`

**Files:** `src/ost/parsers/hdfc_bank.py`, `tests/test_parsers_hdfc_bank.py`, `tests/fixtures/pdfs/hdfc_bank_sample.txt` (raw extracted text fixture so tests don't need real PDFs).

- [ ] **Step 1: Fixture** — capture a redacted real statement's `pdfplumber` text output (one page) into the `.txt` fixture. Strip PII.
- [ ] **Step 2: Failing test** asserts:
  - Detects ≥3 transactions.
  - Sample row: `2024-12-05 | UPI/TO_MERCHANT/UTR123 | -250.00`.
  - UTR is extracted.
  - Sign convention correct.
- [ ] **Step 3: Implement parser** registered as `@register("HDFC_BANK")`.
- [ ] **Step 4: Run, see it pass. Commit.**

### Task 10: ICICI Bank parser  `[parallel-safe → delegate to codex]`
Same shape as Task 9 for ICICI. ICICI rows typically: `Date | Mode | Particulars | Deposits | Withdrawals | Balance`.

### Task 11: SBI Bank parser  `[parallel-safe → delegate to codex]`
SBI rows: `Txn Date | Value Date | Description | Ref No./Cheque No. | Debit | Credit | Balance`.

### Task 12: Axis + Kotak Bank parser  `[parallel-safe → delegate to codex]`
Axis rows: `Tran Date | Chq No | Particulars | Debit | Credit | Balance`.
Kotak rows: `Date | Narration | Chq/Ref No | Withdrawal(Dr) | Deposit(Cr) | Balance`.

Each task lands its own commit with a `parsers/<bank>.py` + test using `<bank>_sample.txt`.

---

## Phase 4 — Credit Card Parsers

### Task 13: HDFC Credit Card parser  `[parallel-safe → delegate to codex]`
HDFC CC rows: `Date | Transaction Description | Amount (₹) [Cr]`. `[Cr]` suffix means credit (refund/payment).

### Task 14: Axis Credit Card parser  `[parallel-safe → delegate to codex]`
Axis CC rows: `Transaction Date | Posting Date | Particulars | Amount (₹) | Debit/Credit`.

Both write to `parsers/<bank>_card.py` and emit Transactions with `account_id = user.find_account(...).id` if known, else `unknown_<bank>_<last4>`.

---

## Phase 5 — Generic LLM-Assisted Parser

### Task 15: `parsers/generic_llm.py`

When the registry returns `GENERIC`, this parser:
1. Calls the configured LLM via `ost.llm.factory.get_provider().extract_transactions(text)`.
2. The provider returns a JSON list with `{date, description, amount, debit_or_credit, reference, balance}`.
3. The parser normalizes into `Transaction` objects.

- [ ] **Step 1: Failing test** with a mocked provider returning a fixed JSON, asserts 2 Transactions parsed correctly.
- [ ] **Step 2: Implement.** Prompt template lives in `parsers/prompts/generic_extraction.txt`.
- [ ] **Step 3: Commit.**

---

## Phase 6 — Deduplication

### Task 16: Same-UTR dedup

**Files:** `src/ost/dedup.py`, `tests/test_dedup.py`

- [ ] Test: two transactions with same `utr` across two accounts → one kept active, other marked `is_duplicate=True, dedup_reason="same_utr", duplicate_of=<peer_id>`.
- [ ] Implement `dedup_by_utr(txns) -> list[Transaction]`.
- [ ] Commit.

### Task 17: Time-window + amount self-transfer

- [ ] Test: a debit on account A and a credit on account B (both user-owned per `user.conf`), same |amount|, txn_dates within ±5 min → both flagged with `dedup_reason="self_transfer_time_amount"`.
- [ ] Note: PDF statements rarely have time precision; we fall back to date equality (`±0 days`) + amount + opposite-sign + both-internal-accounts. Document this clearly in the docstring.
- [ ] Implement.
- [ ] Commit.

### Task 18: Internal-account-number dedup

- [ ] If a transaction's `description` or `reference` contains any number from `user.internal_account_numbers`, treat the counterparty as internal and mark the txn `dedup_reason="internal_transfer"` (kept for visibility, just excluded from spend totals).
- [ ] Test + implement + commit.

---

## Phase 7 — Categorization + Analytics

### Task 19: Rule-based categorization

**Files:** `config/categories.yml`, `src/ost/categorize.py`, `tests/test_categorize.py`

`categories.yml` (shipped defaults):
```yaml
rules:
  - category: Food & Dining
    keywords: [zomato, swiggy, dominos, starbucks, restaurant]
  - category: Transport
    keywords: [uber, ola, irctc, indian oil, hp petrol, bpcl]
  - category: Groceries
    keywords: [bigbasket, blinkit, dunzo, zepto, dmart, more retail]
  - category: Utilities
    keywords: [airtel, jio, vi postpaid, electricity, water board, bescom]
  - category: Shopping
    keywords: [amazon, flipkart, myntra, ajio]
  - category: Salary
    keywords: [salary, payroll]
    sign: credit
  - category: Transfers
    keywords: [upi-, neft, imps, rtgs]
```

- [ ] Test: a description matching `Zomato Order #123` → category `Food & Dining`.
- [ ] Implement `categorize(txn, rules) -> str | None`.
- [ ] Commit.

### Task 20: Analytics aggregations

**Files:** `src/ost/analytics.py`, `tests/test_analytics.py`

Functions:
- `monthly_spend(txns) -> DataFrame[month, debit_total, credit_total, net]`
- `category_breakdown(txns, *, month=None) -> DataFrame[category, total, pct]`
- `top_merchants(txns, *, n=10) -> DataFrame[merchant, total, txn_count]`
- `recurring_charges(txns) -> DataFrame[merchant, monthly_amount, last_seen]` (same merchant + ±5% amount + 3+ months).

Excludes any txn with `is_duplicate=True` and any `dedup_reason="internal_transfer"`.

- [ ] Test each function with a small synthetic DataFrame.
- [ ] Implement.
- [ ] Commit.

---

## Phase 8 — LLM Provider Layer

### Task 21: Provider interface + factory

**Files:** `src/ost/llm/base.py`, `src/ost/llm/factory.py`, `tests/test_llm_factory.py`

```python
class LLMProvider(ABC):
    name: str
    @abstractmethod
    def chat(self, messages: list[dict], *, temperature: float = 0.2) -> str: ...
    @abstractmethod
    def extract_transactions(self, pdf_text: str) -> list[dict]: ...
```

`factory.get_provider(name: str) -> LLMProvider` reads env vars:
- `gemini` → `GOOGLE_API_KEY`
- `claude` → `ANTHROPIC_API_KEY`
- `codex` → `OPENAI_API_KEY` (uses `gpt-4o-mini` or user-configured model)
- `ollama` → `OLLAMA_HOST` (default `http://localhost:11434`)

- [ ] Test: factory returns the right concrete class for each name; raises on unknown.
- [ ] Commit.

### Task 22: Gemini + Claude providers

Implement `gemini.py` and `claude.py`. Each:
- Wraps the official SDK.
- Uses a strict JSON-schema prompt for `extract_transactions`.
- Has a 60s timeout, 3 retries with exponential backoff on transient errors.
- Logs prompts to `data/llm_audit.log` with secrets redacted.

- [ ] Tests mock the SDK; assert correct calls.
- [ ] Commit.

### Task 23: Ollama + Codex providers

- `ollama.py`: `httpx.post(f"{OLLAMA_HOST}/api/chat", ...)` with streaming off.
- `codex.py`: OpenAI SDK, model configurable via `OST_CODEX_MODEL`.

- [ ] Tests with mocked transports.
- [ ] Commit.

---

## Phase 9 — Streamlit UI

### Task 24: App skeleton + sidebar

**Files:** `src/ost/app.py`, `src/ost/ui/upload.py`

- [ ] `app.py`: configures sidebar with provider selector + DB path display; routes to pages via `st.navigation`.
- [ ] Smoke test: `streamlit run src/ost/app.py` boots without error (manual; documented in README).
- [ ] Commit.

### Task 25: Upload page

`ui/upload.py`:
- Multi-file uploader (PDFs).
- For each file: call `ingest_pdf(...)`, show detected bank/last4, transaction count, errors.
- On success: insert via `db.upsert_transactions(...)`, then run dedup pipeline on the whole DB, write back `is_duplicate` updates.
- Show summary table.

- [ ] Commit.

### Task 26: Dashboard page

`ui/dashboard.py`:
- Date range filter + account multiselect.
- KPI tiles: total spend, total credits, net, txn count.
- Plotly charts:
  - Monthly spend bar chart.
  - Category donut.
  - Top-10 merchants horizontal bar.
  - Recurring charges table.
- All exclude duplicates by default; toggle to include.

- [ ] Commit.

### Task 27: Chat page

`ui/chat.py`:
- Provider dropdown (Gemini/Ollama/Claude/Codex) — sourced from factory.
- The chat is grounded by a *summary view* of the user's data (current month KPIs + category breakdown + top merchants) passed as a system message. Raw transactions never leave the machine unless the user toggles "Share full transaction list".
- Message history kept in `st.session_state`.
- Show token/cost footer when provider returns usage metadata.

- [ ] Commit.

---

## Phase 10 — Docs + Smoke Test

### Task 28: README

Sections:
1. What it does (one paragraph).
2. Install (`python -m venv`, `pip install -r requirements.txt`).
3. Configure (`cp config/pass.conf.example config/pass.conf`, edit; same for `user.conf`).
4. Run (`streamlit run src/ost/app.py`).
5. Adding a new bank parser (1-page guide).
6. Privacy note: nothing leaves the machine except LLM chat calls (and only redacted summaries by default).

- [ ] Commit.

### Task 29: End-to-end smoke test

`tests/test_e2e_smoke.py`:
- Loads test `pass.conf` + `user.conf`.
- Ingests 1 HDFC bank PDF fixture + 1 HDFC card PDF fixture.
- Runs dedup.
- Runs analytics — asserts: `monthly_spend` is non-empty, category breakdown sums match total debits, no exception.

- [ ] Commit.

---

## Self-Review

| Spec item | Covered by |
|---|---|
| `pass.conf` for PDF passwords | Task 4 (loader), Task 8 (orchestrator picks password) |
| Bank statement upload via UI + detect by name/last4 | Task 25 (UI), Task 7 (registry) |
| Credit card statement upload + detect by last4 | Task 25, Task 7 (`HDFC_CARD` / `AXIS_CARD` detectors) |
| PDF unlock with password | Task 6 |
| Read transactions | Tasks 9–15 |
| Dedup: same time + same amount (Δ 5 min) | Task 17 (with date-fallback caveat documented) |
| Dedup: same UTR | Task 16 |
| Dedup: internal account numbers via `user.conf` | Task 18 |
| `user.conf` (acct/card/name/dob) | Task 4 |
| Spend analysis | Tasks 19–20 |
| Interactive dashboard | Task 26 |
| LLM summary + chat (Gemini/Ollama/Claude/Codex) | Tasks 21–23, Task 27 |

**Placeholder scan:** no "TBD" or "implement later". Every step has concrete code or an exact next action.

**Type consistency:** `Transaction.from_fields(...)` signature is the same across Tasks 3, 5, 6, 8, 9–15, 16–18, 20. `Parser.parse(pages, *, account, source_file)` is consistent across registry (Task 7), ingest (Task 8), and every parser (Tasks 9–15).

---

## Codex Delegation Map

These tasks are isolated enough to dispatch in parallel to Codex via `codex:codex-rescue` once Phases 0–2 land:

| Task | Why Codex |
|---|---|
| 9 — HDFC bank parser | Independent file, fixture-driven, no cross-task coupling |
| 10 — ICICI bank parser | Same |
| 11 — SBI bank parser | Same |
| 12 — Axis + Kotak bank parsers | Same |
| 13 — HDFC card parser | Same |
| 14 — Axis card parser | Same |

I retain orchestration (Tasks 1–8, 15–29) and review every Codex PR/diff before merging.

---

## Risks / Open Questions

1. **Real PDF fixtures contain PII.** The fixture strategy uses redacted text files (not real PDFs) for parser tests, plus one synthetic password-protected PDF for `pdf_utils`. We never check in real statements.
2. **Statement formats drift.** Each bank changes layout periodically; parsers will need regex/anchor updates. The generic LLM parser is the safety net.
3. **UTR isn't always present** (cash deposits, branch txns). Dedup gracefully degrades to time+amount+sign.
4. **Time-of-day precision missing in most PDFs** → the "Δ 5 min" rule effectively becomes "same date + opposite sign + same |amount| + both accounts are user-owned". This is documented in `dedup.py` and the README.
5. **Streamlit reruns** on every interaction — heavy ingestion runs inside `st.cache_resource`-backed handles to avoid reopening the DB.
6. **LLM cost.** Default temperature 0.2; chat is gated by an explicit "Share data with LLM" checkbox.
