"""Streamlit entry point — Expense Tracker dashboard.

Run with:

    ./run.sh
    # or
    .venv/bin/python -m streamlit run src/ost/app.py
"""
from __future__ import annotations

import os
import sqlite3
import sys
from datetime import date, datetime  # noqa: F401
from decimal import Decimal
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import streamlit as st  # noqa: E402

from ost import llm_keys  # noqa: E402
from ost._period import fy_bounds, fy_label_for_date, month_bounds  # noqa: E402
from ost.demo_seed import clear as clear_demo  # noqa: E402
from ost.services import AppContext  # noqa: E402
from ost.ui import _theme, chat, dashboard, transactions_view, upload  # noqa: E402

st.set_page_config(
    page_title="Expense Tracker",
    page_icon="◆",
    layout="wide",
    initial_sidebar_state="expanded",
)
_theme.apply()


@st.cache_resource
def _ctx() -> AppContext:
    return AppContext.boot()


def _db_stats(ctx: AppContext) -> dict:
    """Compute sidebar stats from real data.

    `fy_expenses`/`fy_income` are scoped to the FY that contains the most recent
    transaction in the DB (not the system FY, which would be empty for old demo data).
    `this_month_*` are scoped to the calendar month of the most recent transaction.
    """
    with sqlite3.connect(ctx.db.path) as c:
        c.row_factory = sqlite3.Row
        n_total = c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        n_active = c.execute("SELECT COUNT(*) FROM transactions WHERE is_duplicate = 0").fetchone()[0]
        n_stmts = c.execute("SELECT COUNT(*) FROM uploaded_statements").fetchone()[0]

        last_row = c.execute(
            "SELECT MAX(txn_date) FROM transactions WHERE is_duplicate = 0"
        ).fetchone()
        last_date = date.fromisoformat(last_row[0]) if last_row[0] else None

        def _totals(start: date, end: date) -> tuple[float, float, int]:
            r = c.execute(
                """SELECT
                    COALESCE(SUM(CAST(amount AS REAL)) FILTER (WHERE CAST(amount AS REAL) < 0), 0),
                    COALESCE(SUM(CAST(amount AS REAL)) FILTER (WHERE CAST(amount AS REAL) > 0), 0),
                    COUNT(*)
                   FROM transactions
                   WHERE is_duplicate = 0 AND txn_date BETWEEN ? AND ?""",
                (start.isoformat(), end.isoformat()),
            ).fetchone()
            return float(r[0] or 0), float(r[1] or 0), int(r[2] or 0)

        fy_expenses = fy_income = 0.0
        month_expenses = month_income = 0.0
        fy_n = month_n = 0
        fy_lbl = month_lbl = "—"

        if last_date:
            fy_s, fy_e = fy_bounds(last_date)
            fy_debit, fy_credit, fy_n = _totals(fy_s, fy_e)
            fy_expenses = abs(fy_debit)
            fy_income = fy_credit
            fy_lbl = fy_label_for_date(last_date)

            m_s, m_e = month_bounds(last_date)
            m_debit, m_credit, month_n = _totals(m_s, m_e)
            month_expenses = abs(m_debit)
            month_income = m_credit
            month_lbl = f"{last_date.strftime('%b')} {fy_lbl}"

    return {
        "total": n_total,
        "active": n_active,
        "statements": n_stmts,
        "fy_expenses": fy_expenses,
        "fy_income": fy_income,
        "fy_net": fy_income - fy_expenses,
        "fy_n": fy_n,
        "fy_label": fy_lbl,
        "month_expenses": month_expenses,
        "month_income": month_income,
        "month_n": month_n,
        "month_label": month_lbl,
        "last_date": last_date,
    }


def _check_optional_deps() -> dict[str, bool]:
    out: dict[str, bool] = {}
    for mod in ("pikepdf", "pdfplumber", "plotly", "anthropic", "google.generativeai", "openai"):
        try:
            __import__(mod)
            out[mod] = True
        except ImportError:
            out[mod] = False
    return out


def _provider_label() -> str:
    """Return the human label for the currently configured LLM provider."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "Anthropic · claude"
    if os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY"):
        return "Google · gemini"
    host = os.environ.get("OLLAMA_HOST", "localhost:11434").replace("http://", "")
    model = os.environ.get("OST_OLLAMA_MODEL", "llama3.1:8b")
    return f"Ollama · {model}"


def _fmt_inr_short(value: float) -> str:
    """Format INR with K/L suffix and sign."""
    sign = ""
    if value < 0:
        sign = "-"
    elif value > 0:
        sign = "+"
    v = abs(value)
    if v >= 100_000:
        return f"{sign}₹{v / 100_000:.2f}L"
    if v >= 1_000:
        return f"{sign}₹{v / 1_000:.1f}K"
    return f"{sign}₹{v:,.0f}"


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

NAV_ITEMS = [
    ("📊", "Dashboard"),
    ("📋", "Transactions"),
    ("🔍", "Review"),
    ("📑", "Audit Log"),
    ("✨", "AI Insights"),
    ("💬", "Finance Chat"),
    ("⚙️", "Settings"),
]


def _sidebar(ctx: AppContext, stats: dict) -> str:
    with st.sidebar:
        # Brand subtitle: use the FY that actually contains the user's data.
        # Fall back to the system FY if the DB is empty.
        fy_for_brand = stats["fy_label"]
        if fy_for_brand == "—":
            fy_for_brand = fy_label_for_date(date.today())
        initials = "".join(p[0] for p in (ctx.user.profile.full_name or "U").split()[:2]).upper() or "U"
        st.markdown(
            f"""
            <div class="ost-brand-row">
                <div class="ost-brand-logo">{initials}</div>
                <div class="ost-brand-text">
                    <div class="ost-brand-name">Expense Tracker</div>
                    <div class="ost-brand-sub">{ctx.user.profile.full_name} · {fy_for_brand}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown('<div class="ost-nav-label">Navigation</div>', unsafe_allow_html=True)

        labels = [f"{icon}  {name}" for icon, name in NAV_ITEMS]
        labels[1] = f"📋  Transactions   ({stats['active']})"
        names = [name for _, name in NAV_ITEMS]

        # Deep-link: ?page=Dashboard / Transactions / Chat / etc.
        qp_page = st.query_params.get("page")
        default_idx = 0
        if qp_page and qp_page in names:
            default_idx = names.index(qp_page)

        choice = st.radio(
            "nav", labels,
            index=default_idx, label_visibility="collapsed", key="ost_nav"
        )
        page = NAV_ITEMS[labels.index(choice)][1]

        st.markdown("---")
        st.markdown('<div class="ost-stats-label">Quick Stats</div>', unsafe_allow_html=True)

        net_color = "var(--c-green)" if stats["fy_net"] >= 0 else "var(--c-red)"
        st.markdown(
            f"""
            <div class="ost-stat">
              <div class="ost-stat-label">FY Expenses</div>
              <div class="ost-stat-value" style="color: var(--c-red);">{_fmt_inr_short(stats['fy_expenses']).lstrip('+')}</div>
              <div class="ost-stat-sub">{stats['fy_n']} transactions · {stats['fy_label']}</div>
            </div>
            <div class="ost-stat">
              <div class="ost-stat-label">FY Income</div>
              <div class="ost-stat-value" style="color: var(--c-green);">{_fmt_inr_short(stats['fy_income']).lstrip('+')}</div>
              <div class="ost-stat-sub">{stats['fy_label']}</div>
            </div>
            <div class="ost-stat">
              <div class="ost-stat-label">Net Flow</div>
              <div class="ost-stat-value" style="color: {net_color};">{_fmt_inr_short(stats['fy_net'])}</div>
              <div class="ost-stat-sub">{stats['fy_label']}</div>
            </div>
            <div class="ost-stat">
              <div class="ost-stat-label">This Month</div>
              <div class="ost-stat-value" style="color: var(--c-yellow);">{_fmt_inr_short(stats['month_expenses']).lstrip('+')}</div>
              <div class="ost-stat-sub">{stats['month_label']} · {stats['month_n']} txn</div>
            </div>
            <div class="ost-stat">
              <div class="ost-stat-label">Last Fetch</div>
              <div class="ost-stat-value" style="font-size: 13px; color: var(--text-2);">{datetime.now().strftime('%H:%M:%S')}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # ── LLM provider quick-switch ──────────────────────────────────────
        conf = llm_keys.load(ctx.settings.llm_conf)
        ready = llm_keys.configured_providers(conf)
        if ready:
            st.markdown("---")
            st.markdown('<div class="ost-stats-label">LLM Provider</div>', unsafe_allow_html=True)
            cur = conf.default_provider if conf.default_provider in ready else ready[0]
            picked = st.selectbox(
                "active provider",
                options=ready,
                index=ready.index(cur),
                format_func=lambda p: p.title(),
                key="ost_active_provider",
                label_visibility="collapsed",
            )
            if picked != conf.default_provider:
                conf = llm_keys.LLMConfig(default_provider=picked, providers=conf.providers)
                llm_keys.save(ctx.settings.llm_conf, conf)
                llm_keys.apply_to_env(conf, overwrite=True)
                st.toast(f"Provider → {picked}", icon="✅")
                st.rerun()
            st.caption("Configure keys in Settings →")

        with st.expander("System", expanded=False):
            deps = _check_optional_deps()
            ok = sum(deps.values())
            st.caption(f"deps: {ok}/{len(deps)} loaded")
            for mod, v in deps.items():
                glyph = "●" if v else "○"
                clr = "var(--c-green)" if v else "var(--text-3)"
                st.markdown(
                    f'<div style="font-family:Geist Mono,monospace; font-size:11px;">'
                    f'<span style="color:{clr}">{glyph}</span>&nbsp; {mod}</div>',
                    unsafe_allow_html=True,
                )
            if st.button("Clear demo data", key="clear_demo_btn"):
                n = clear_demo(ctx.db)
                st.toast(f"Cleared {n} demo rows", icon="🧹")
                st.rerun()

    return page


# ---------------------------------------------------------------------------
# Top header bar
# ---------------------------------------------------------------------------

def _header(ctx: AppContext, page: str, stats: dict) -> None:
    """Render the page title strip. Right-side actions show the live data window
    (period covered + transaction count) — useful, not decorative."""
    sub_fy = stats["fy_label"] if stats["fy_label"] != "—" else fy_label_for_date(date.today())
    has_data = stats["last_date"] is not None
    data_window = ""
    if has_data:
        data_window = (
            f'<div class="ost-pill"><span class="ost-pill-dot"></span>'
            f"{stats['active']} txns · {stats['fy_label']}</div>"
        )
    st.markdown(
        f"""
        <div class="ost-header">
            <div>
                <div class="ost-header-title">{page}</div>
                <div class="ost-header-sub">{ctx.user.profile.full_name} · {sub_fy}</div>
            </div>
            <div class="ost-header-actions">
                {data_window}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Bottom status bar
# ---------------------------------------------------------------------------

def _status_bar(ctx: AppContext, stats: dict) -> None:
    now = datetime.now().strftime("%H:%M:%S")
    provider = _provider_label()
    st.markdown(
        f"""
        <div class="ost-statusbar">
            <div class="ost-statusbar-left">
                <span><span class="live-dot"></span>WebSocket</span>
                <span>Last updated: <strong>{now}</strong></span>
                <span>{stats['active']} transactions</span>
            </div>
            <div class="ost-statusbar-right">
                <span>{provider}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    try:
        ctx = _ctx()
    except FileNotFoundError as e:
        st.error(str(e))
        st.stop()

    stats = _db_stats(ctx)
    page = _sidebar(ctx, stats)
    _header(ctx, page, stats)

    if page == "Dashboard":
        dashboard.render(ctx)
    elif page == "Transactions":
        transactions_view.render(ctx)
    elif page == "Review":
        st.info("Review queue coming soon — flagged transactions that need manual classification will land here.")
    elif page == "Audit Log":
        upload.render(ctx)  # reuse upload page for the audit log of statements
    elif page == "AI Insights":
        st.info("AI Insights coming soon — auto-generated spend summaries and anomaly detection.")
    elif page == "Finance Chat":
        chat.render(ctx)
    elif page == "Settings":
        _settings_page(ctx)

    _status_bar(ctx, stats)


def _settings_page(ctx: AppContext) -> None:
    """Settings — LLM keys, model overrides, default provider."""
    conf = llm_keys.load(ctx.settings.llm_conf)
    snap = llm_keys.status(conf)

    # ── Default provider selector ─────────────────────────────────────────
    st.markdown("### LLM Provider")
    st.caption("Pick your default LLM. The Chat page can override this per-session.")
    providers = list(llm_keys.ALL_PROVIDERS)
    labels = []
    for p in providers:
        dot = "🟢" if snap[p]["configured"] else "⚪"
        src = snap[p]["source"]
        suffix = ""
        if src == "env":
            suffix = " · from env"
        elif src == "missing":
            suffix = " · no key"
        labels.append(f"{dot} {p.title()}{suffix}")
    cur_idx = providers.index(conf.default_provider) if conf.default_provider in providers else 0
    picked_label = st.segmented_control(
        "Default provider", options=labels, default=labels[cur_idx],
        label_visibility="collapsed", key="settings_default_provider",
    )
    picked = providers[labels.index(picked_label)] if picked_label else conf.default_provider
    if picked != conf.default_provider:
        conf = llm_keys.LLMConfig(default_provider=picked, providers=conf.providers)
        llm_keys.save(ctx.settings.llm_conf, conf)
        llm_keys.apply_to_env(conf, overwrite=True)
        st.toast(f"Default provider → {picked}", icon="✅")
        st.rerun()

    st.markdown("---")

    # ── Per-provider key forms ────────────────────────────────────────────
    st.markdown("### API Keys")
    st.caption("Stored locally in `config/llm.conf` (perms 0600, git-ignored). "
               "Environment variables, if set, take precedence — useful for CI.")

    # Claude
    with st.container(border=True):
        s = snap["claude"]
        st.markdown(f"**Claude (Anthropic)** &nbsp; {'🟢 configured · ' + str(s['source']) if s['configured'] else '⚪ not configured'}",
                    unsafe_allow_html=True)
        cur_key = conf.provider_value("claude", "api_key") or ""
        cur_model = conf.provider_value("claude", "model") or ""
        c1, c2 = st.columns([3, 2])
        new_key = c1.text_input(
            "API key", value=cur_key, type="password",
            placeholder="sk-ant-…", key="settings_claude_key",
            help="Find at console.anthropic.com → Settings → API Keys",
        )
        new_model = c2.text_input(
            "Model (optional)", value=cur_model,
            placeholder=llm_keys.DEFAULT_MODELS["claude"], key="settings_claude_model",
        )
        b1, b2, _ = st.columns([1, 1, 3])
        if b1.button("Save", key="save_claude"):
            conf = llm_keys.upsert_provider(conf, "claude", api_key=new_key, model=new_model)
            llm_keys.save(ctx.settings.llm_conf, conf)
            llm_keys.apply_to_env(conf, overwrite=True)
            st.toast("Claude key saved", icon="✅")
            st.rerun()
        if cur_key and b2.button("Clear", key="clear_claude"):
            conf = llm_keys.upsert_provider(conf, "claude", api_key="", model="")
            llm_keys.save(ctx.settings.llm_conf, conf)
            os.environ.pop("ANTHROPIC_API_KEY", None)
            os.environ.pop("OST_CLAUDE_MODEL", None)
            st.toast("Claude key cleared", icon="🧹")
            st.rerun()

    # Gemini
    with st.container(border=True):
        s = snap["gemini"]
        st.markdown(f"**Gemini (Google)** &nbsp; {'🟢 configured · ' + str(s['source']) if s['configured'] else '⚪ not configured'}",
                    unsafe_allow_html=True)
        cur_key = conf.provider_value("gemini", "api_key") or ""
        cur_model = conf.provider_value("gemini", "model") or ""
        c1, c2 = st.columns([3, 2])
        new_key = c1.text_input(
            "API key", value=cur_key, type="password",
            placeholder="AIza…", key="settings_gemini_key",
            help="Find at aistudio.google.com → Get API key",
        )
        new_model = c2.text_input(
            "Model (optional)", value=cur_model,
            placeholder=llm_keys.DEFAULT_MODELS["gemini"], key="settings_gemini_model",
        )
        b1, b2, _ = st.columns([1, 1, 3])
        if b1.button("Save", key="save_gemini"):
            conf = llm_keys.upsert_provider(conf, "gemini", api_key=new_key, model=new_model)
            llm_keys.save(ctx.settings.llm_conf, conf)
            llm_keys.apply_to_env(conf, overwrite=True)
            st.toast("Gemini key saved", icon="✅")
            st.rerun()
        if cur_key and b2.button("Clear", key="clear_gemini"):
            conf = llm_keys.upsert_provider(conf, "gemini", api_key="", model="")
            llm_keys.save(ctx.settings.llm_conf, conf)
            os.environ.pop("GOOGLE_API_KEY", None)
            os.environ.pop("GEMINI_API_KEY", None)
            os.environ.pop("OST_GEMINI_MODEL", None)
            st.toast("Gemini key cleared", icon="🧹")
            st.rerun()

    # Ollama (no key, just host + model)
    with st.container(border=True):
        st.markdown("**Ollama (local)** &nbsp; 🟢 ready")
        cur_host = conf.provider_value("ollama", "host") or ""
        cur_model = conf.provider_value("ollama", "model") or ""
        c1, c2 = st.columns([3, 2])
        new_host = c1.text_input(
            "Host", value=cur_host,
            placeholder=llm_keys.DEFAULT_OLLAMA_HOST, key="settings_ollama_host",
        )
        new_model = c2.text_input(
            "Model", value=cur_model,
            placeholder=llm_keys.DEFAULT_MODELS["ollama"], key="settings_ollama_model",
        )
        if st.button("Save", key="save_ollama"):
            conf = llm_keys.upsert_provider(conf, "ollama", host=new_host, model=new_model)
            llm_keys.save(ctx.settings.llm_conf, conf)
            llm_keys.apply_to_env(conf, overwrite=True)
            st.toast("Ollama settings saved", icon="✅")
            st.rerun()

    st.markdown("---")
    st.markdown("### Paths")
    with st.container(border=True):
        st.markdown(
            f"""
            <div style='font-family: Geist Mono, monospace; font-size: 12px;'>
            <div style='color: var(--text-3);'>llm config</div>
            <div style='color: var(--text-1);'>{ctx.settings.llm_conf}</div>
            <div style='color: var(--text-3); margin-top:10px;'>pass.conf</div>
            <div style='color: var(--text-1);'>{ctx.settings.pass_conf}</div>
            <div style='color: var(--text-3); margin-top:10px;'>user.conf</div>
            <div style='color: var(--text-1);'>{ctx.settings.user_conf}</div>
            <div style='color: var(--text-3); margin-top:10px;'>categories.yml</div>
            <div style='color: var(--text-1);'>{ctx.settings.categories_conf}</div>
            <div style='color: var(--text-3); margin-top:10px;'>SQLite</div>
            <div style='color: var(--text-1);'>{ctx.db.path}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


if __name__ == "__main__":
    main()
