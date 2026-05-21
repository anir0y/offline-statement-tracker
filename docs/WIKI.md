# Technical Wiki — Offline Statement Tracker

> Deep technical reference for builders and contributors. For a quick install / feature tour, start at the [README](../README.md).

**Audience.** Engineers extending the tool, integrating new banks, debugging a misbehaving parser, deploying, or auditing the privacy posture.

---

## Table of contents

1. [Architecture overview](#architecture-overview)
2. [Data flow](#data-flow)
3. [Configuration model](#configuration-model)
4. [PDF unlock + bank detection](#pdf-unlock--bank-detection)
5. [Parsers](#parsers)
6. [Deduplication](#deduplication)
7. [Categorization](#categorization)
8. [Analytics + period math](#analytics--period-math)
9. [LLM provider layer](#llm-provider-layer)
10. [UI layer (Streamlit theming)](#ui-layer-streamlit-theming)
11. [Database schema](#database-schema)
12. [Validation](#validation)
13. [Simulation harness](#simulation-harness)
14. [Adding a new bank parser](#adding-a-new-bank-parser)
15. [Adding a new LLM provider](#adding-a-new-llm-provider)
16. [Deployment](#deployment)
17. [Testing strategy](#testing-strategy)
18. [Troubleshooting](#troubleshooting)

---

## Architecture overview

```
                ┌───────────────────────────────────┐
                │       Streamlit (src/ost/app.py)  │  ← single process
                │  sidebar nav │ header │ pages     │
                └───────────────┬───────────────────┘
                                │
        ┌───────────────────────┴──────────────────────────────┐
        │                                                      │
        ▼                                                      ▼
┌────────────────┐                                  ┌────────────────────┐
│  services.py   │ AppContext (cached)              │   ui/ pages        │
│  ingest_and_   │                                  │   upload / dash    │
│  persist, …    │                                  │   transactions/chat│
└───┬────────┬───┘                                  └────────┬───────────┘
    │        │                                               │
    │        │            ┌──────────────────────────────────┘
    │        │            ▼
    │        │     ┌───────────────┐
    │        │     │  analytics.py │  pandas-free aggregations
    │        │     │  dedup.py     │  3 strategies
    │        │     │  categorize.py│  YAML rule-based
    │        │     └──────┬────────┘
    │        │            │
    │        ▼            ▼
    │   ┌─────────┐  ┌──────────┐
    │   │  db.py  │  │  models  │  Pydantic
    │   │ SQLite  │  │ Account/ │
    │   │  WAL    │  │ Txn/User │
    │   └─────────┘  └──────────┘
    │
    ▼
┌──────────────────────────────────────────┐
│           ingest.py                      │
│  ┌──────────────────────────────────┐    │
│  │  pdf_utils.py                    │    │
│  │  pikepdf unlock → pdfplumber     │    │
│  └──────────────┬───────────────────┘    │
│                 ▼                        │
│  ┌──────────────────────────────────┐    │
│  │  parsers/registry.py             │    │
│  │  detect_bank() → get_parser()    │    │
│  └──────────────┬───────────────────┘    │
│                 ▼                        │
│  ┌──────────────────────────────────┐    │
│  │  parsers/{hdfc,icici,...}.py     │    │
│  │  one regex parser per bank       │    │
│  │  parsers/generic_llm.py          │    │
│  │  ↳ uses llm/ for unknown banks   │    │
│  └──────────────────────────────────┘    │
└──────────────────────────────────────────┘
```

**One process, one DB.** No background workers. All ingestion is synchronous during upload. SQLite in WAL mode handles concurrent reads from the Streamlit pages cleanly.

**One conceptual boundary: the network.** Only the `llm/` providers cross it (and only on user action). PDF unlock, parsing, dedup, categorization, analytics, and storage are 100% local.

---

## Data flow

1. **User uploads a PDF** on the Audit Log page.
2. **`services.ingest_and_persist`** writes the file to a temp path, then:
3. **`ingest.ingest_pdf`** tries to open without a password; on `WrongPasswordError`, iterates `config/pass.conf` rules until one works.
4. **`pdf_utils.unlock_and_extract`** returns one string per page via `pikepdf` + `pdfplumber`.
5. **`parsers.registry.detect_bank(text)`** returns `(bank_code, last4)` by regex matching.
6. **`parsers.registry.get_parser(code)`** returns a `Parser` instance (or the `GenericLLMParser` fallback).
7. The parser produces a list of `Transaction` objects with deterministic SHA-256 IDs.
8. **`db.upsert_transactions`** inserts with `INSERT OR IGNORE` (idempotent by primary key) inside a transaction.
9. **`db.record_statement`** logs the file hash and updates per-statement counts.
10. **`services.recategorize`** rewrites the `category` column using `config/categories.yml`.
11. **`services.reconcile_dedup`** runs all three dedup strategies, writes back `is_duplicate` / `duplicate_of` / `dedup_reason`.
12. **`st.rerun()`** kicks Streamlit to refresh the sidebar KPI and dashboard.

The same flow runs from the **Load demo data** button via `demo_seed.seed`.

---

## Configuration model

### `config/user.conf` (YAML)

```yaml
user:
  full_name: "Jane Doe"
  dob: "1990-01-15"
  pan: "ABCDE1234F"       # optional, never sent to LLMs
  mobile: "+919999999999" # optional

accounts:
  - id: hdfc_sb_main
    type: bank
    bank: HDFC_BANK
    account_number: "50100123456789"
    last4: "6789"
    name_on_account: "JANE DOE"
    nickname: "HDFC Savings"
  - id: hdfc_cc
    type: card
    bank: HDFC_CARD
    card_number_last4: "5678"
    nickname: "HDFC Regalia"
```

Validated by `validation.validate_user_conf` (`ostt-validate` CLI):
- Duplicate account `id` → **ERROR**.
- Unknown `bank` code → **WARNING** (no bundled parser, will fall back to LLM).
- Card with no `card_number_last4` → **ERROR** (cannot be matched to statements).
- Bank account with no `account_number` → **WARNING** (self-transfer dedup will skip it).
- Bad PAN format (not `[A-Z]{5}[0-9]{4}[A-Z]`) → **WARNING**.

### `config/pass.conf` (YAML)

```yaml
passwords:
  - bank: HDFC_BANK
    last4: "1234"
    password: "EXACT_PWD"
  - bank: HDFC_BANK
    password: "BANK_WIDE_FALLBACK"
  - last4: "9999"
    password: "LAST4_FALLBACK"
  - default: "GLOBAL_FALLBACK"
```

`config_loader.resolve_password` walks four tiers in order: **exact (bank, last4) → bank-only → last4-only → default**. Returns `None` if nothing matches.

`validation.validate_password_rules` warns on:
- An account that no rule could possibly cover (and no `default` exists).
- Placeholder text (`REPLACE_WITH_…`, `EXAMPLE`, `CHANGEME`) — **ERROR** because the demo template values will silently fail.

### `config/categories.yml`

```yaml
rules:
  - category: Food & Dining
    keywords: [zomato, swiggy, dominos, starbucks, restaurant]
  - category: Salary
    keywords: [salary, payroll]
    sign: credit
```

Optional `sign: credit|debit` constrains a rule to only match incoming/outgoing transactions. Otherwise all rules apply to either side.

---

## PDF unlock + bank detection

`pdf_utils.unlock_and_extract(path, password=None)`:

1. Open with `pikepdf.Pdf.open(path, password=password or "")`.
2. On `pikepdf.PasswordError`, re-raise as `WrongPasswordError` (a tighter exception so callers can recover).
3. Re-save the decrypted PDF to an in-memory buffer.
4. Iterate pages with `pdfplumber`, calling `.extract_text() or ""` on each.

The buffer round-trip lets `pdfplumber` see the decrypted content without writing the unlocked PDF to disk.

`parsers.registry.detect_bank(text)`:

A list of `(bank_code, [compiled_regex, ...])` is evaluated in order. The first bank whose **any** pattern matches wins. **`HDFC_CARD` is listed before `HDFC_BANK`** so a credit-card statement that also mentions "HDFC Bank Credit Card" matches the more specific code.

Last-4 extraction:
- **Card statements** — `Card\s+(?:no\.?|number|ending)?\s*[:#]?\s*(?:XXXX[\s-]*)*(?:ending(?:\s+in)?\s*[-:]?\s*)?(\d{4})\b`.
- **Bank statements** — `(?:A/?c|Account)\s*(?:No\.?|Number)?\s*[:#]?\s*([X*\d]{6,})`, then take the trailing 4 digits.

---

## Parsers

Every parser implements `Parser.parse(pages: list[str], *, account: Account | None, source_file: str) -> list[Transaction]` and is registered via `@register("BANK_CODE")`.

The shape is consistent across the 7 bundled parsers:

1. Match a **line-level regex** anchored on a leading date and trailing amount block.
2. **Extract the body** (narration) between the dates.
3. **Parse the trailing amounts** with `_common.find_money_tokens` — pulls all `[\d,]+\.\d{2}` tokens, returning Indian-format-aware `Decimal` values.
4. **Determine sign** — bank-specific. Some statements use a `Dr`/`Cr` flag, others use two amount columns (debit / credit), HDFC uses a single column + narration cues (`CR-`, `INT.PD`, etc.).
5. Extract **UTR** (`UTR\d{10,22}`) and **reference** (`UPI/...`, `IMPS/...`, `N123...`) via `_common.extract_utr` / `_common.extract_reference`.
6. Construct a `Transaction.from_fields(...)` which produces a **deterministic SHA-256 id** from `(account_id, txn_date, amount, reference, description)`.

### Column-layout quick reference

| Bank | Columns (left → right) | Sign source |
| --- | --- | --- |
| HDFC Bank | Date · Narration · Chq/Ref · Value Date · Withdrawal · Deposit · Balance | Narration cues (`CR-`, `INT.PD`) when only one amount column populated; otherwise the column that's populated |
| ICICI Bank | Date · Particulars · DR/CR · Amount · Balance | Explicit `DR`/`CR` flag |
| SBI Bank | Txn Date · Value Date · Description · Ref · Debit · Credit · Balance | Whichever of (Debit, Credit) is non-zero |
| Axis Bank | Tran Date · Chq · Particulars · Debit · Credit · Balance | Same as SBI |
| Kotak Bank | Date · Narration · Chq/Ref · Amount(Dr/Cr) · Balance | Amount has `(Dr)` or `(Cr)` suffix |
| HDFC Card | Date · Description · Amount[ Cr] | ` Cr` suffix denotes credit (refund); everything else is a charge (debit) |
| Axis Card | Tran Date · Posting Date · Particulars · Amount · Dr/Cr | Explicit flag |

### Fixture-based tests

We test parsers against **redacted text fixtures** in `tests/fixtures/pdfs/<bank>_sample.txt`, not real password-protected PDFs. The text fixture is what `unlock_and_extract` would produce for that bank. This:

- Keeps PII out of the repo.
- Makes tests fast and deterministic.
- Lets you add new banks by hand-redacting a real statement once.

The only test that actually exercises `pikepdf` is `tests/test_pdf_utils.py`, which generates a synthetic encrypted PDF at runtime using `reportlab` (a dev dep).

### Generic LLM-assisted parser

`parsers/generic_llm.py` is the safety net. If `detect_bank` returns `GENERIC`, this parser:

1. Loads the prompt at `parsers/prompts/generic_extraction.txt`.
2. Substitutes the statement text.
3. Calls `llm.factory.get_provider().extract_transactions(text)`.
4. Coerces the JSON response into `Transaction` objects.

The prompt forbids markdown fencing and mandates a strict JSON-array schema (`date`, `description`, `amount`, `direction`, `reference`, `balance`). `_jsonparse.parse_json_array` is forgiving — strips fenced blocks, finds the first `[...]`, falls back to `[]` on parse failure.

For tests, `GenericLLMParser(extractor=lambda text: [...])` injects a fake extractor — no real LLM call needed.

---

## Deduplication

`dedup.run_all` runs three strategies in sequence:

### 1. Same-UTR (`dedup_by_utr`)

Group transactions by `utr`. Any group with ≥2 transactions: keep the **earliest** as primary, mark the rest `is_duplicate=True, dedup_reason="same_utr", duplicate_of=<primary_id>`.

### 2. Self-transfer (`dedup_self_transfers`)

Pair user-owned-account debits with user-owned-account credits of the same |amount|, within a configurable time window (default ±5 min).

**Caveat: PDF statements rarely carry txn time-of-day.** When no time can be parsed from the narration (regex `\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b`), the rule degrades to *same date + opposite sign + same |amount| + both accounts internal*. This is documented in the function docstring and the README.

### 3. Internal-account reference (`dedup_internal_account_refs`)

If a transaction's `description` or `reference` contains an account number (or card last-4) listed in `user.conf`, flag it `dedup_reason="internal_transfer"`. These transactions stay in the DB (auditable) but are excluded from spend totals by `analytics._eligible`.

### Composition

`run_all` deduplicates the deduplicators — once a row is flagged by an earlier strategy, later strategies skip it (except `internal_transfer`, which is informational and can co-exist).

---

## Categorization

`categorize.categorize(txn, rules)` walks the rules in declaration order:

1. Skip if `rule.sign == "credit"` and the txn is a debit (or vice versa).
2. Lowercased description matches any keyword via substring — return the rule's `category`.
3. No match → returns `None` (rendered as "Uncategorized").

Why substring-and-lowercase: real-world descriptions are messy (`"UPI/ZOMATO ORDER/UTR123 PRN456"`). Word-boundary regex would miss `Zomato Online`, `Zomato@axisb`, etc. Substring keeps the configuration simple and resilient.

For LLM-assisted categorization (future): a generic provider can suggest categories on Uncategorized rows. Not currently wired — the rule file is good enough for ~90% in the demo corpus.

---

## Analytics + period math

### Period helpers (`_period.py`)

Indian financial year runs **April 1 → March 31**.

- `fy_for_date(d) -> (start_year, end_year_2digit)` — FY containing `d`.
- `fy_label_for_date(d) -> "FY 2024-25"`.
- `fy_bounds(d) -> (april_1, march_31)`.
- `month_bounds(d) -> (first, last)` — leap-year aware.
- `previous_month_bounds(d) -> (first, last)` of the month before `d`.
- `resolve_timeline(picked, anchor, data_min, data_max) -> Period` — converts a UI pill choice (`"YTD"`, `"May"`, `"Custom"`) into a clamped `(start, end, label)`.
- `pct_change(curr, prev) -> float | None` — signed % change, `None` when `prev == 0`.

### Aggregations (`analytics.py`)

- `monthly_spend(txns) -> list[MonthlySpend]` — buckets by `YYYY-MM`, sums signed amounts. Excludes duplicates and `internal_transfer`.
- `category_breakdown(txns, *, month=None) -> list[CategoryBreakdown]` — debits only, by category, with percent of grand total.
- `top_merchants(txns, *, n=10) -> list[MerchantStat]` — debits only, grouped by `_merchant_key` (which strips transit-mode prefixes, city/`PVT LTD` noise, and trailing `@handle` / `/UTR` tokens).
- `recurring_charges(txns, *, min_months=3, amount_tolerance_pct=5) -> list[RecurringCharge]` — same-merchant rows whose amount stays within ±tolerance across ≥`min_months` distinct months.

`_merchant_key` is the bottleneck of merchant identification. It:

1. Strips known transit prefixes (`UPI-`, `IMPS-`, `NEFT-`, `RTGS-`, `BIL-`, `POS-`, `PG-`).
2. Splits on the first `/` and `@` to drop UPI handles.
3. Drops trailing 5+ uppercase-alphanumeric tokens (UTR/RRN signatures).
4. Splits on whitespace + hyphens.
5. Removes tokens from both ends that match `_NOISE_TOKENS` (PVT, LTD, IN, INDIA, city names, ATM, WDL, CR, DR, etc.) or are pure punctuation/digits.
6. Falls back to the raw uppercased input if cleanup yields less than 2 chars.

This handles the most common Indian banking narration patterns. It's intentionally regex-and-set-based — no ML, no fuzzy matching — so the behavior is auditable.

---

## LLM provider layer

### Credential storage

Two layers, with env vars on top:

1. **`config/llm.conf`** (YAML, git-ignored, mode `0600`) — written by the **Settings** page when the user pastes a key. Schema:

   ```yaml
   default_provider: claude
   providers:
     claude:
       api_key: "sk-ant-…"
       model: "claude-sonnet-4-6"
     gemini:
       api_key: "AIza…"
       model: "gemini-2.5-pro"
     ollama:
       host: "http://localhost:11434"
       model: "llama3.1:8b"
   ```

2. **Environment variables** — the providers themselves read `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY` / `GEMINI_API_KEY`, etc. `llm_keys.apply_to_env(conf, overwrite=False)` is called on boot — it reflects file values into `os.environ` with `setdefault` semantics, so an env var, if set, wins. The Settings page calls `apply_to_env(conf, overwrite=True)` after a save so the running process actually picks up the new key without a restart.

`llm_keys.status(conf)` returns a per-provider snapshot used by the UI: `{configured: bool, source: 'env'|'file'|'default'|'missing', model: str}`.

### Provider base + factory

`llm/base.py` defines `LLMProvider`:

```python
class LLMProvider(ABC):
    name: str
    default_model: str
    @abstractmethod
    def chat(self, messages: list[dict], *, temperature: float = 0.2) -> str: ...
    @abstractmethod
    def extract_transactions(self, statement_text: str) -> list[dict]: ...
```

Three concrete providers. Each lazily imports its SDK so a missing dep only breaks that one provider:

| Provider | SDK | Env vars |
| --- | --- | --- |
| `claude.py` | `anthropic` | `ANTHROPIC_API_KEY`, `OST_CLAUDE_MODEL` |
| `gemini.py` | `google.generativeai` | `GOOGLE_API_KEY` / `GEMINI_API_KEY`, `OST_GEMINI_MODEL` |
| `ollama.py` | `httpx` (no SDK — direct HTTP) | `OLLAMA_HOST`, `OST_OLLAMA_MODEL` |

`factory.get_provider(name)`:

- Reads `name` from arg → `OST_LLM_PROVIDER` env → default `"claude"`.
- Validates against `PROVIDER_NAMES = ("claude", "gemini", "ollama")`.
- Returns an instance; constructor raises `RuntimeError("…_API_KEY is not set.")` immediately if credentials are missing (good for fail-fast).

`_jsonparse.parse_json_array` is the schema-coercion layer for `extract_transactions`. It tolerates `python```json fences, leading prose, and trailing chatter — extracts the first `[ ... ]`, returns `[]` on failure.

### What the LLM sees

The **Chat** page builds a `grounding` markdown payload from the **active (non-duplicate) transactions** in the current DB:

- Last 6 months of (spend, credits, net) totals.
- Top 10 categories with % and absolute totals.
- Top 10 merchants with txn counts.
- **Optional** (toggle off by default): raw transactions list, one per line.

PAN, mobile, DOB, account numbers, and card last-4 from `user.conf` are **never** included.

### Chat composition

```python
messages = [
    {"role": "system", "content": "You are a personal-finance assistant. … " + grounding},
    *st.session_state.chat_history,
]
reply = provider.chat(messages, temperature=0.2)
```

The history persists in `st.session_state`. The provider abstracts away SDK quirks (Anthropic uses `system` as a separate parameter, Gemini collapses everything into a single user turn, Ollama uses standard `messages`).

---

## UI layer (Streamlit theming)

Two stylesheets:

- **`src/ost/ui/_theme.py`** — `apply()` injects ~400 lines of CSS into the page on every run. Sets Streamlit theme via `.streamlit/config.toml` (`primaryColor = "#ffffff"`) so brand-color leaks (the default Streamlit red border on active controls) are eliminated at the source.
- **`src/ost/ui/_plotly_theme.py`** — `style(fig)` applies the matching dark palette to any Plotly figure (transparent paper, mono ticks, sage-for-credit / rust-for-debit colorway).

### Palette (CSS variables)

| Variable | Hex | Use |
| --- | --- | --- |
| `--bg-base` | `#0a0a0d` | Page background |
| `--bg-elev` | `#111118` | Sidebar |
| `--bg-card` | `#16161f` | Cards / panels |
| `--bg-hover` | `#1d1d28` | Hover surfaces |
| `--text-1` | `#ffffff` | Primary text |
| `--text-2` | `#b4b4c0` | Secondary |
| `--text-3` | `#6b6b78` | Muted captions |
| `--c-green` | `#10b981` | Credits / income |
| `--c-red` | `#ef4444` | Debits / expenses |
| `--c-cyan` | `#22d3ee` | Savings rate / transport |
| `--c-yellow` | `#facc15` | Subscriptions / this-month |
| `--c-pink` | `#f472b6` | Travel |
| `--c-blue` | `#3b82f6` | Other / investments |
| `--c-purple` | `#a855f7` | Transfers / BNPL |
| `--c-orange` | `#fb923c` | Utilities |

### Typography

- **Geist** (Google Fonts) for body and headings — modern fintech sans.
- **Geist Mono** for all numeric values (with `font-variant-numeric: tabular-nums` so digits don't shift width row-to-row).
- **Material Symbols Outlined** for icons. Streamlit's default icon variant is *Rounded*, which doesn't always ship; we explicitly `@import` Outlined and CSS-alias.

### Quirks fought

A few non-obvious Streamlit behaviors we had to work around:

1. **`st.segmented_control` active state** marks the active button with `kind="segmented_controlActive"`, not `aria-pressed`. The inner `<p>` has `overflow: hidden` + a tight `line-height` that can clip glyphs at exact pixel boundaries. We added explicit `overflow: visible !important` on descendants.
2. **Material icon ligatures** require the icon's font-family to NOT be overridden by our `font-family: Geist !important` rule on `.stApp *`. The fix: an explicit selector `[data-testid="stIconMaterial"] { font-family: 'Material Symbols Outlined' !important }`.
3. **`st.tabs()` is client-side** — switching tabs doesn't trigger a script rerun. We use a sidebar `st.radio` for navigation instead, which DOES trigger a rerun on selection. After mutating DB state (e.g. loading demo data), we call `st.rerun()` explicitly.
4. **System `streamlit` vs venv `streamlit`** — `pip install streamlit` puts a shebanged shim at `/opt/homebrew/bin/streamlit` whose interpreter may differ from your project venv. `run.sh` always invokes `.venv/bin/python -m streamlit` to avoid this.

---

## Database schema

```sql
CREATE TABLE transactions (
  id TEXT PRIMARY KEY,         -- sha256(account_id|date|amount|reference|description)[:16]
  account_id TEXT NOT NULL,
  txn_date TEXT NOT NULL,      -- ISO YYYY-MM-DD
  posted_date TEXT,
  amount TEXT NOT NULL,        -- Decimal stringified
  currency TEXT NOT NULL DEFAULT 'INR',
  description TEXT NOT NULL,
  merchant TEXT,
  reference TEXT,
  utr TEXT,
  balance_after TEXT,
  category TEXT,
  raw_row TEXT NOT NULL,       -- JSON
  source_file TEXT NOT NULL,
  source_page INTEGER,
  is_duplicate INTEGER NOT NULL DEFAULT 0,
  duplicate_of TEXT,
  dedup_reason TEXT,
  inserted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX ix_txn_account_date ON transactions(account_id, txn_date);
CREATE INDEX ix_txn_utr ON transactions(utr);
CREATE INDEX ix_txn_amount_date ON transactions(amount, txn_date);

CREATE TABLE uploaded_statements (
  file_hash TEXT PRIMARY KEY,
  filename TEXT NOT NULL,
  bank TEXT NOT NULL,
  last4 TEXT,
  uploaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  txn_count INTEGER NOT NULL DEFAULT 0
);
```

### Behavior

- **`journal_mode = WAL`** + `synchronous = NORMAL` for safe concurrent reads alongside writes.
- **`INSERT OR IGNORE`** on PK collision → idempotent re-uploads (the same PDF re-uploaded inserts zero new rows).
- **`record_statement`** accumulates `txn_count` rather than overwriting, preserving the original `uploaded_at` for the first ingestion.
- **`upsert_transactions`** wraps the entire `executemany` in an explicit `BEGIN`/`COMMIT` so a malformed row aborts the whole batch rather than leaving a partial state.
- **Amounts stored as TEXT** (Decimal stringified) to avoid float-precision drift. Reads convert back to `Decimal` in `db.list_transactions`.

---

## Validation

`validation.py` ships two layers:

```python
issues = run_all_validations(user=user, passwords=passwords, db=db)
```

Each `Issue` has `code`, `severity` (`error`/`warning`/`info`), `message`, optional `context`.

CLI:

```bash
ostt-validate                # checks config + DB
ostt-validate --data-only    # skips config (useful in CI)
ostt-validate --home /path/to/project
```

Exit code is non-zero when there's at least one error.

### Issue catalog

| Code | Severity | Trigger |
| --- | --- | --- |
| `ACCOUNT_DUP_ID` | error | Two accounts with the same `id` in user.conf |
| `ACCOUNT_UNKNOWN_BANK` | warning | Bank code not in the known set |
| `ACCOUNT_MISSING_NUMBER` | warning | Bank account with no `account_number` |
| `CARD_MISSING_LAST4` | error | Card account with no `card_number_last4` |
| `ACCOUNT_NO_LAST4` | warning | Account can't be matched to statements by last4 |
| `PAN_BAD_FORMAT` | warning | PAN doesn't match `[A-Z]{5}[0-9]{4}[A-Z]` |
| `PASS_EMPTY` | warning | No password rules at all |
| `PASS_NO_RULE_FOR_ACCOUNT` | warning | An account is unreachable by any rule and there's no default |
| `PASS_PLACEHOLDER` | error | Rule still has `REPLACE_WITH_…` style template text |
| `DUP_ORPHAN` | error | `is_duplicate=1` row points to a `duplicate_of` that doesn't exist |
| `BAD_AMOUNT` | error | Amount column doesn't parse as Decimal |
| `BAD_DATE` | error | `txn_date` doesn't parse as ISO |
| `DATE_TOO_OLD` | warning | `year < 2000` (usually a parsing bug) |
| `DATE_FUTURE` | warning | Date is after today |
| `BAD_RAW_ROW` | error | `raw_row` JSON is malformed |
| `DUP_SELF` | error | A row marks itself as duplicate with a non-internal reason |
| `UNKNOWN_ACCOUNT` | info | Transactions landed under `unknown_<bank>_<last4>` — add the account to user.conf |

---

## Simulation harness

```bash
ostt-simulate --months 12 --seed 42
```

`simulation.synthesize(user, months, seed)` generates deterministic transactions:

- Salary credit on the 1st of every month into the first bank account.
- Rent debit on the 2nd.
- Two IMPS self-transfers per month between the user's first two bank accounts (same UTR on both legs — exercises the dedup).
- Card payoff on the 28th: a debit on the bank + an equal credit on the card (exercises internal-account-ref dedup).
- 24 merchants with cadences (daily/weekly/monthly/occasional) and amount ranges. Monthly merchants anchor on a per-merchant deterministic day-of-month so subscriptions look like real subscriptions.
- ~55% of merchant spend goes to the card, the rest to bank UPI/POS — same distribution as a typical urban Indian wallet.

The harness then runs the full pipeline (persist → dedup → categorize → analytics → validate) and asserts:

| Invariant | Threshold |
| --- | --- |
| Transactions count | ≥ `months × 30` |
| Months covered | ≥ `months − 1` |
| `credit_total` | strictly > 0 |
| `spend_total` | strictly < 0 |
| `dedup_flags` | ≥ 1 (self-transfers should fire) |
| `recurring_detected` | ≥ 1 when `months ≥ 3` |
| `categorized_pct` | ≥ 50% |
| `validation_errors` | == 0 |

The same harness is also a pytest test (`tests/test_simulation.py`) — so regressions in any layer (parser, dedup, analytics, categorize) will fail CI even before a real PDF touches the code.

---

## Adding a new bank parser

A new bank takes about an hour. Steps:

1. **Get a redacted sample.** Run `pdf_utils.unlock_and_extract` on a real statement, scrub PII, save the resulting text as `tests/fixtures/pdfs/<bank>_sample.txt`.
2. **Pick a canonical code.** Convention: `<BANK>_BANK` or `<BANK>_CARD`, e.g. `YES_BANK`.
3. **Register a detector.** Add a `(code, [regex…])` entry to `parsers/registry.DETECTORS`. Order matters: more specific patterns (e.g. card before bank for the same brand) go first.
4. **Write the parser.**

```python
# src/ost/parsers/yes_bank.py
from __future__ import annotations
import re
from ..models import Account, Transaction
from ._common import extract_reference, extract_utr, find_money_tokens, parse_date, split_lines
from .base import Parser
from .registry import register

TXN_RX = re.compile(
    r"^(?P<date>\d{2}[/-]\d{2}[/-]\d{2,4})\s+"
    r"(?P<body>.+?)\s+"
    r"(?P<amounts>[\d.,]+\s+[\d.,]+\s+[\d.,]+)$"
)

@register("YES_BANK")
class YesBankParser(Parser):
    bank_code = "YES_BANK"

    def parse(self, pages, *, account, source_file):
        out: list[Transaction] = []
        acct_id = account.id if account else "unknown_YES_BANK"
        for line in split_lines(pages):
            m = TXN_RX.match(line)
            if not m:
                continue
            d = parse_date(m.group("date"))
            if not d:
                continue
            body = m.group("body").strip()
            money = find_money_tokens(m.group("amounts"))
            if len(money) != 3:
                continue
            debit, credit, balance = money
            amount = credit if credit > 0 else -debit
            out.append(Transaction.from_fields(
                account_id=acct_id, txn_date=d, amount=amount,
                description=body, reference=extract_reference(body),
                utr=extract_utr(body), balance_after=balance,
                raw_row={"line": line}, source_file=source_file,
            ))
        return out
```

5. **Register in autoload.** Add the import line to `parsers/registry.autoload_parsers()`.
6. **Add tests.** Mirror `tests/test_parsers_others.py` — assert row count, sign convention, key amounts/dates, and that the account-id maps correctly when the user has a matching `user.conf` entry.
7. **Run** `pytest -q` — all green = ready.

If you don't want to write a parser, do nothing: `detect_bank` will return `GENERIC` and the LLM-assisted parser handles it.

---

## Adding a new LLM provider

```python
# src/ost/llm/<name>.py
from __future__ import annotations
import os
from pathlib import Path
from ._jsonparse import parse_json_array
from .base import LLMProvider

PROMPT_PATH = Path(__file__).resolve().parents[1] / "parsers" / "prompts" / "generic_extraction.txt"

class MyProvider(LLMProvider):
    name = "myprovider"
    default_model = "my-default-model"

    def __init__(self, model=None, api_key=None):
        self.model = model or os.environ.get("OST_MYPROV_MODEL") or self.default_model
        self._api_key = api_key or os.environ.get("MYPROV_API_KEY")
        if not self._api_key:
            raise RuntimeError("MYPROV_API_KEY is not set.")
        import myprov  # lazy import
        self._client = myprov.Client(self._api_key)

    def chat(self, messages, *, temperature=0.2):
        # Map messages to provider format and return reply text
        ...

    def extract_transactions(self, statement_text):
        prompt = PROMPT_PATH.read_text().replace("{STATEMENT_TEXT}", statement_text)
        text = self.chat([{"role": "user", "content": prompt}], temperature=0.0)
        return parse_json_array(text)
```

Then in `factory.py`:

```python
PROVIDER_NAMES = ("claude", "gemini", "ollama", "myprovider")
# ...
if name == "myprovider":
    from .myprovider import MyProvider
    return MyProvider()
```

The lazy import + `RuntimeError` on missing creds pattern means the provider gracefully no-ops if the SDK isn't installed or the env var is missing.

---

## Deployment

The app is designed for **single-user local-only** use. We're not optimizing for multi-tenant cloud — that would require auth, per-tenant DBs, audit logging, etc. that we deliberately don't build.

That said, here are sane single-user remote deployments:

### Run on a private VM / homelab

```bash
# install deps once
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .

# put config + DB on persistent storage
mkdir -p /data/ostt/{config,data}
cp config/*.example /data/ostt/config/
# edit /data/ostt/config/{pass,user}.conf

# launch under your process manager (systemd / pm2 / docker compose)
OST_HOME=/data/ostt .venv/bin/python -m streamlit run src/ost/app.py \
  --server.address 127.0.0.1 \
  --server.port 8501 \
  --server.headless true
```

Front with **Caddy** or **nginx** + **Tailscale / Cloudflare Tunnel** to expose only to yourself.

### Tailscale + Caddy minimal example

```
ostt.your-tailnet.ts.net {
    reverse_proxy localhost:8501
}
```

### Don't expose to the public internet

This app has no authentication. The local-only design is a feature. If you really must put it on the open web, wrap it in a strict allowlist (Cloudflare Access, Tailscale Funnel, etc.) — never put the raw Streamlit port out.

### Backups

Snapshot `~/data/ostt/data/statements.db` periodically. Restic, BorgBackup, or even a daily `cp` to an external drive works fine — the DB is small (kilobytes per month of statements).

### Environment variables (full list)

| Var | Purpose | Default |
| --- | --- | --- |
| `OST_HOME` | Project root override | `cwd` |
| `OST_LLM_PROVIDER` | Default provider for chat | `claude` |
| `ANTHROPIC_API_KEY` | Claude provider | — |
| `OST_CLAUDE_MODEL` | Claude model override | `claude-sonnet-4-6` |
| `GOOGLE_API_KEY` / `GEMINI_API_KEY` | Gemini provider | — |
| `OST_GEMINI_MODEL` | Gemini model override | `gemini-2.5-pro` |
| `OLLAMA_HOST` | Ollama base URL | `http://localhost:11434` |
| `OST_OLLAMA_MODEL` | Ollama model | `llama3.1:8b` |

---

## Testing strategy

We have three test families:

1. **Unit tests** — pure functions, no I/O. `test_models`, `test_config_loader`, `test_registry`, `test_categorize`, `test_analytics`, `test_period`, `test_llm_factory` (with mocked SDKs), `test_validation`.
2. **DB integration tests** — temp SQLite paths via `tmp_path`. `test_db`, `test_dedup`, `test_e2e_smoke`.
3. **Pipeline tests** — `test_simulation` runs the full ingest→dedup→categorize→analytics flow on synthetic data and asserts invariants. This is the strongest regression guard — if any layer breaks, the simulation invariants fail.

`tests/conftest.py` adds `src/` to `sys.path` so tests can `from ost import ...` cleanly.

The `test_pdf_utils` test is auto-skipped when `pikepdf` + `reportlab` aren't installed — useful for environments where binary deps are awkward.

Run all:

```bash
.venv/bin/python -m pytest -q          # ~0.3s for 96 tests
```

For coverage:

```bash
.venv/bin/python -m pytest --cov=src/ost --cov-report=term-missing
```

---

## Troubleshooting

### "Could not unlock <file>.pdf with any configured password"

Your `pass.conf` doesn't have a matching rule. Check the four-tier resolution:

1. exact `(bank, last4)` 2. bank-only 3. last4-only 4. default

`ostt-validate` will warn you when an account has no reachable rule.

### Streamlit shows red borders / weird buttons

Your Streamlit picked up the default brand red. Make sure `.streamlit/config.toml` has `primaryColor = "#ffffff"` and that you're launching from the venv (`./run.sh`).

### Material icons render as `keyboard_arrow_right` text

The Material Symbols font isn't loading. Three likely causes:

1. No network at startup (Google Fonts CDN unreachable) — restart with network up.
2. CSP blocks fonts.googleapis.com — relax it or self-host the font.
3. The global `font-family: Geist !important` is overriding the icon's font. Make sure `[data-testid="stIconMaterial"]` carve-out exists in `_theme.py`.

### LLM provider error: `ANTHROPIC_API_KEY is not set`

Set the env var or switch the provider on the chat page. Providers are constructed lazily, so the error only fires when you actually try to chat.

### Dashboard says "No transactions yet" even after upload

Streamlit's `st.tabs()` is client-side and doesn't rerun the script. After ingestion the page should auto-call `st.rerun()` (see `services.ingest_and_persist` and `upload.render`). If it doesn't, click any sidebar nav item to force a rerun.

### Sidebar deps show ❌ but I installed them

You're running Streamlit on a different interpreter than the one with the deps. Use `./run.sh` instead of `streamlit run …`.

---

## Where to read next

- [README](../README.md) — install + feature tour.
- [Plan document](superpowers/plans/2026-05-19-offline-statement-tracker.md) — the original implementation plan and design decision log.
- The source — everything is < 4000 LOC in `src/ost/`; reading it top to bottom is feasible.
