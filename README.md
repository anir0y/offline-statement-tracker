# Offline Statement Tracker

> Local-only personal-finance tracker. Drop in your password-protected bank and credit-card PDFs, get a fintech-grade dashboard with dedup, categorization, and an LLM chat assistant. **Nothing leaves your machine** except outbound LLM calls (and even those only see anonymized aggregates by default).

<p align="center">
  <a href="#install"><img alt="python" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white"></a>
  <a href="#install"><img alt="streamlit" src="https://img.shields.io/badge/streamlit-1.48-FF4B4B?logo=streamlit&logoColor=white"></a>
  <a href="#tests"><img alt="tests" src="https://img.shields.io/badge/tests-96%20passing-22C55E"></a>
  <a href="#license"><img alt="license" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <a href="#"><img alt="status" src="https://img.shields.io/badge/status-stable-22C55E"></a>
</p>

---

## Screenshots

| Dashboard | Transactions |
| --- | --- |
| ![Dashboard overview](docs/screenshots/01-dashboard.png) | ![Transactions register](docs/screenshots/02-transactions.png) |

| Live transaction feed + category breakdown | Finance chat |
| --- | --- |
| ![Feed and breakdown](docs/screenshots/03-feed-breakdown.png) | ![Finance chat](docs/screenshots/04-chat.png) |

| Settings — manage LLM keys & switch providers |
| --- |
| ![Settings](docs/screenshots/05-settings.png) |

> **First time?** Boot the app, hit **Audit Log → Load demo data** to populate the dashboard instantly with 34 fixture transactions across 7 statements (5 banks + 2 credit cards). No real data leaves your laptop.

---

## What it does

- **Ingests password-protected PDF statements** — bank & credit card. Passwords resolve via a precedence-ordered `pass.conf`.
- **Auto-detects the bank / card** by header text + last-4 digit fingerprint. Routes to a per-bank regex parser; falls back to an LLM-assisted parser for unknown banks.
- **Deduplicates self-transfers** across accounts via three strategies (UTR match, time-window+amount, internal-account-number-in-narration).
- **Categorizes** transactions via a YAML rules file (keyword → category). Editable to taste.
- **Surfaces spend** through an interactive Streamlit dashboard: KPIs, monthly income vs expenses, category donut, recurring subscriptions, top merchants, live transaction feed.
- **LLM chat** grounded in your data — Claude, Gemini, or local Ollama. Only aggregated summaries are sent by default; raw transaction sharing is opt-in per chat.
- **Validation + simulation** CLIs prove the pipeline is healthy under synthetic load.

## Supported banks (out of the box)

| Bank | Code | Type |
| --- | --- | --- |
| HDFC Bank | `HDFC_BANK` | savings/current |
| ICICI Bank | `ICICI_BANK` | savings/current |
| State Bank of India | `SBI_BANK` | savings/current |
| Axis Bank | `AXIS_BANK` | savings/current |
| Kotak Mahindra | `KOTAK_BANK` | savings/current |
| HDFC Credit Card | `HDFC_CARD` | credit card |
| Axis Credit Card | `AXIS_CARD` | credit card |
| Anything else | `GENERIC` | LLM-assisted fallback |

Adding a new bank takes about an hour — see [the Wiki](docs/WIKI.md#adding-a-new-bank-parser).

---

## Install

```bash
git clone https://github.com/anir0y/offline-statement-tracker.git
cd offline-statement-tracker

python3 -m venv .venv
source .venv/bin/activate

pip install -e .
pip install -r requirements.txt
```

Optional: `pip install -r requirements-dev.txt` to enable the synthetic-PDF fixture generator used by the `pikepdf` test.

## Configure

```bash
cp config/pass.conf.example config/pass.conf
cp config/user.conf.example config/user.conf
```

Both files are **`.gitignore`d**. Edit them with your real values:

- **`config/pass.conf`** — PDF passwords. Match precedence: exact `(bank, last4)` → bank-only → last4-only → default.
- **`config/user.conf`** — your profile (name, DOB, PAN) and owned accounts (used to recognize internal self-transfers during dedup).
- **`config/categories.yml`** (optional) — keyword → category rules.

Verify config + DB integrity any time:

```bash
ostt-validate
```

## Run

```bash
./run.sh
# or: .venv/bin/python -m streamlit run src/ost/app.py
```

The `run.sh` wrapper *always* launches from the project venv (never the system `streamlit` binary, whose shebang can point at the wrong interpreter — a real trap on macOS with multiple Pythons).

Open <http://localhost:8501>. On the **Audit Log** tab, click **Load demo data** to populate the dashboard, or drop in real PDFs.

---

## LLM providers

Two ways to provide credentials, either works:

**A. From the UI** (easiest) — open **Settings** in the app, paste your API key into the provider's card, click **Save**. Keys persist to `config/llm.conf` (mode `0600`, git-ignored). The running process picks them up immediately — no restart needed. Switch the default provider from the **LLM Provider** dropdown in the sidebar.

**B. From environment variables** (CI / 12-factor) — env vars take precedence over `config/llm.conf` if both are set.

| Provider | Env var (for key) | Optional model override |
| --- | --- | --- |
| `claude` (default) | `ANTHROPIC_API_KEY` | `OST_CLAUDE_MODEL` |
| `gemini` | `GOOGLE_API_KEY` or `GEMINI_API_KEY` | `OST_GEMINI_MODEL` |
| `ollama` (local) | — | `OLLAMA_HOST`, `OST_OLLAMA_MODEL` |

Set the default provider via `OST_LLM_PROVIDER=gemini` or the sidebar dropdown. The **Finance Chat** page also lets you override per-session.

---

## Tests

```bash
.venv/bin/python -m pytest -q
```

**96 tests** covering:
- Pydantic models, config loaders, SQLite CRUD
- PDF unlock (round-trip via a synthetic encrypted PDF)
- Bank/card detection registry (`detect_bank`)
- 7 bank/CC parsers against redacted text fixtures
- Generic LLM-assisted parser with injected extractor
- Dedup strategies (UTR, self-transfer, internal account)
- Categorize + analytics (monthly spend, category, top merchants, recurring)
- LLM provider factory (mocked SDKs)
- End-to-end smoke test
- FY/period math (`fy_for_date`, `month_bounds`, `resolve_timeline`, `pct_change`)
- Data + config validators
- Full simulation harness (deterministic, 12-month synthetic data)

## Simulation

Generate ~700 plausible Indian-banking transactions across 12 months, run them through the full pipeline, and assert pipeline invariants:

```bash
ostt-simulate --months 12 --seed 42
```

```
========================================================================
 SIMULATION REPORT
========================================================================
  transactions           742
  months_covered         13
  dedup_flags            105
  duplicate_pct          14.15
  categorized_pct        90.3
  spend_total            -2067722.01
  credit_total           1125590.38
  recurring_detected     81
  validation_issues      0
  validation_errors      0

✓ All invariants satisfied.
```

---

## Privacy stance

- `pass.conf` and `user.conf` are git-ignored. **Never** check them in.
- The SQLite DB at `data/statements.db` is also git-ignored.
- **Outbound LLM calls** send ONLY: monthly aggregates, category percentages, top merchants. Raw rows leave the box **only** when the user ticks "Send full transaction list" on the chat page.
- PAN, mobile, and DOB from `user.conf` are **never** sent to LLMs.

---

## Repo layout

```
src/ost/
├── app.py              # Streamlit entry
├── _period.py          # Indian-FY math, timeline resolution
├── _logging.py         # Rotating file logger
├── settings.py         # Paths, env
├── models.py           # Pydantic: Account, Transaction, UserProfile
├── config_loader.py    # pass.conf / user.conf loaders + password resolution
├── db.py               # SQLite schema + CRUD (WAL mode, idempotent)
├── pdf_utils.py        # pikepdf unlock + pdfplumber text extract
├── ingest.py           # Ingest orchestrator (try multiple passwords, route to parser)
├── dedup.py            # UTR / self-transfer / internal-account strategies
├── categorize.py       # Rule-based categorization
├── analytics.py        # Monthly / category / merchant / recurring
├── services.py         # AppContext + high-level helpers used by the UI
├── validation.py       # Config + data integrity checks (CLI: ostt-validate)
├── simulation.py       # Synthetic-data harness (CLI: ostt-simulate)
├── demo_seed.py        # Seed bundled fixture data into the live DB
├── parsers/
│   ├── base.py, registry.py, _common.py
│   ├── hdfc_bank.py, icici_bank.py, sbi_bank.py, axis_bank.py, kotak_bank.py
│   ├── hdfc_card.py, axis_card.py
│   ├── generic_llm.py   # LLM-assisted fallback
│   └── prompts/generic_extraction.txt
├── llm/
│   ├── base.py, factory.py, _jsonparse.py
│   ├── claude.py, gemini.py, ollama.py
└── ui/
    ├── _theme.py        # CSS palette + typography
    ├── _plotly_theme.py # Chart styling
    ├── upload.py, dashboard.py, transactions_view.py, chat.py
tests/                    # 96 tests across all of the above
docs/
├── WIKI.md               # Technical deep-dive
└── screenshots/          # README assets
config/
├── pass.conf.example
├── user.conf.example
└── categories.yml
.streamlit/config.toml    # Streamlit theme (dark, primary white)
```

---

## Next steps

- See [`docs/WIKI.md`](docs/WIKI.md) for deep architecture, adding banks, dedup rules, and deployment notes.
- See [`docs/superpowers/plans/2026-05-19-offline-statement-tracker.md`](docs/superpowers/plans/2026-05-19-offline-statement-tracker.md) for the original implementation plan and decision log.

## License

MIT — see [LICENSE](LICENSE).

## Acknowledgements

Built with [Streamlit](https://streamlit.io), [pdfplumber](https://github.com/jsvine/pdfplumber), [pikepdf](https://pikepdf.readthedocs.io), [pandas](https://pandas.pydata.org), [plotly](https://plotly.com/python/), and the [Anthropic](https://docs.anthropic.com), [Google Gemini](https://ai.google.dev), and [Ollama](https://ollama.com) APIs.

Fonts: [Geist](https://vercel.com/font) (Vercel), [Material Symbols](https://fonts.google.com/icons) (Google).
