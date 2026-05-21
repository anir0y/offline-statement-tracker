from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
import streamlit as st

try:
    import plotly.express as px  # type: ignore
    import plotly.graph_objects as go  # type: ignore
    HAS_PLOTLY = True
except ImportError:
    px = None
    go = None
    HAS_PLOTLY = False

from .._period import (
    fy_bounds,
    fy_label_for_date,
    month_bounds,
    pct_change,
    previous_month_bounds,
    resolve_timeline,
)
from ..analytics import (
    _merchant_key,
    category_breakdown,
    monthly_spend,
    top_merchants,
)
from ..models import Transaction
from ..services import AppContext
from ._plotly_theme import SEQUENCE as _PLOTLY_SEQ
from ._plotly_theme import style as _style_plotly
from ._theme import PALETTE


# --- formatting helpers ---------------------------------------------------

def _fmt_inr(value, *, decimals: int = 2, sign: bool = False) -> str:
    if value is None:
        return "—"
    v = float(value)
    pfx = ""
    if sign:
        pfx = "+" if v > 0 else ("-" if v < 0 else "")
    elif v < 0:
        pfx = "-"
    v = abs(v)
    if v >= 100_000:
        return f"{pfx}₹{v / 100_000:.{decimals}f}L"
    if v >= 1_000:
        return f"{pfx}₹{v / 1_000:.1f}K"
    return f"{pfx}₹{v:,.0f}"


def _short_merchant(desc: str) -> str:
    """Pull the cleanest brand name from a description for use in labels.

    Returns up to ~2 significant words (e.g. "Bpcl Petrol", "Netflix Subscription",
    "Payment Received").
    """
    HARD_MAP = {
        "INT.PD": "Bank Interest",
        "INT.CR": "Bank Interest",
        "PAYMENT": "Payment Received",
        "THANK": "Payment Received",
        "BPCL": "Bpcl Petrol",
        "UPI": "UPI Transfer",
        "IMPS": "IMPS Transfer",
        "NEFT": "NEFT Transfer",
        "ATM": "ATM Withdrawal",
        "ATW": "ATM Withdrawal",
    }
    NOISE = {"UPI", "IMPS", "NEFT", "POS", "BIL", "ATM", "WDL", "CASH", "ATW",
             "PVT", "LTD", "LIMITED", "IN", "INDIA", "ORDER", "RECEIVED", "CR",
             "DR", "BANK", "TO", "FROM", "BY", "TRANSFER"}
    parts = (desc or "").upper().replace("/", " ").replace("-", " ").split()
    # Hard-map: if any token matches a known prefix, use the canonical name.
    # Strip trailing colons / numeric suffixes ("INT.PD:01" → "INT.PD").
    for p in parts:
        token = p.split(":")[0].rstrip(".,;")
        if token in HARD_MAP:
            return HARD_MAP[token]
    # Otherwise, find first 1-2 meaningful tokens
    meaningful: list[str] = []
    for p in parts:
        clean = p.strip(":.,;@")
        if clean in NOISE or clean.isdigit() or len(clean) <= 2:
            continue
        if "@" in clean or "UTR" in clean or any(c.isdigit() for c in clean):
            continue
        meaningful.append(clean.title())
        if len(meaningful) >= 2:
            break
    if not meaningful:
        return (parts[0] if parts else "—")[:24].title()
    return " ".join(meaningful)[:30]


# --- data accessors -------------------------------------------------------

def _rows_to_transactions(rows: list[dict]) -> list[Transaction]:
    return [
        Transaction(
            id=r["id"], account_id=r["account_id"], txn_date=r["txn_date"],
            posted_date=r.get("posted_date"), amount=r["amount"],
            currency=r.get("currency") or "INR",
            description=r["description"], merchant=r.get("merchant"),
            reference=r.get("reference"), utr=r.get("utr"),
            balance_after=r.get("balance_after"), category=r.get("category"),
            raw_row=r["raw_row"] if isinstance(r["raw_row"], dict) else {},
            source_file=r["source_file"], source_page=r.get("source_page"),
            is_duplicate=r.get("is_duplicate", False),
            duplicate_of=r.get("duplicate_of"), dedup_reason=r.get("dedup_reason"),
        )
        for r in rows
    ]


def _data_date_range(ctx: AppContext) -> tuple[date, date] | None:
    with sqlite3.connect(ctx.db.path) as c:
        cur = c.execute("SELECT MIN(txn_date), MAX(txn_date) FROM transactions WHERE is_duplicate = 0")
        lo, hi = cur.fetchone()
    if not lo or not hi:
        return None
    return date.fromisoformat(lo), date.fromisoformat(hi)


def _totals_for_period(ctx: AppContext, start: date, end: date) -> tuple[Decimal, Decimal]:
    """Return (total_spend, total_income) for [start, end]."""
    with sqlite3.connect(ctx.db.path) as c:
        cur = c.execute(
            """SELECT
                COALESCE(SUM(CAST(amount AS REAL)) FILTER (WHERE CAST(amount AS REAL) < 0), 0),
                COALESCE(SUM(CAST(amount AS REAL)) FILTER (WHERE CAST(amount AS REAL) > 0), 0)
               FROM transactions
               WHERE is_duplicate = 0 AND txn_date BETWEEN ? AND ?""",
            (start.isoformat(), end.isoformat()),
        )
        debits, credits = cur.fetchone()
    return Decimal(str(-debits or 0)), Decimal(str(credits or 0))


# --- empty-state ----------------------------------------------------------

def _empty_state() -> None:
    st.markdown(
        """
        <div class="ost-panel" style="text-align:center; padding: 48px 24px;">
          <div style="font-size: 18px; color: var(--text-1); font-weight: 600; margin-bottom: 8px;">
            No transactions yet
          </div>
          <div style="font-size: 13px; color: var(--text-3); margin-bottom: 20px;">
            Switch to the <strong>Audit Log</strong> tab and click "Load demo data" to populate the dashboard.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# --- KPI + category card primitives --------------------------------------

def _kpi_card(label: str, value: str, sub: str, color: str,
              trend_pct: float | None = None, trend_invert: bool = False) -> str:
    """trend_invert=True means 'down is good' (e.g. Total Expenses going down is good)."""
    trend_html = ""
    if trend_pct is not None:
        if trend_invert:
            cls = "ost-kpi-trend" if trend_pct < 0 else "ost-kpi-trend down"
        else:
            cls = "ost-kpi-trend" if trend_pct > 0 else "ost-kpi-trend down"
        arrow = "↑" if trend_pct > 0 else "↓"
        trend_html = f'<div class="{cls}">{arrow} {abs(trend_pct):.0f}% MoM</div>'
    return f"""
    <div class="ost-kpi" style="--kpi-color: {color};">
      <div class="ost-kpi-label">{label}</div>
      <div class="ost-kpi-value">{value}</div>
      <div class="ost-kpi-sub">{sub}</div>
      {trend_html}
    </div>
    """


def _cat_card(label: str, value: str, sub: str, color: str) -> str:
    return f"""
    <div class="ost-cat" style="--cat-color: {color};">
      <div class="ost-cat-label">{label}</div>
      <div class="ost-cat-value">{value}</div>
      <div class="ost-cat-sub">{sub}</div>
    </div>
    """


CATEGORY_COLOR_MAP = {
    "Food & Dining": PALETTE["red"],
    "Shopping": PALETTE["green"],
    "Subscriptions": PALETTE["yellow"],
    "Entertainment": PALETTE["yellow"],
    "Transport": PALETTE["cyan"],
    "Travel": PALETTE["pink"],
    "Utilities": PALETTE["orange"],
    "Health & Pharmacy": PALETTE["rose"],
    "Groceries": PALETTE["green"],
    "Salary": PALETTE["green"],
    "Transfers": PALETTE["purple"],
    "ATM": PALETTE["text3"],
    "Insurance": PALETTE["yellow"],
    "Investments": PALETTE["blue"],
}


# --- render ---------------------------------------------------------------

MONTHS = ["YTD", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Custom"]


def render(ctx: AppContext) -> None:
    data_range = _data_date_range(ctx)
    if data_range is None:
        _empty_state()
        return

    data_min, data_max = data_range

    # ── Timeline strip ────────────────────────────────────────────────────
    tl_col1, tl_col2 = st.columns([5, 1])
    with tl_col1:
        picked = st.segmented_control(
            "Timeline",
            options=MONTHS,
            default="YTD",
            label_visibility="collapsed",
            key="timeline_pick",
        )
    period = resolve_timeline(picked, anchor=data_max, data_min=data_min, data_max=data_max)
    fy_lbl = period.fy_label

    with tl_col2:
        st.markdown(
            f"<div style='text-align: right; font-family: Geist Mono, monospace; "
            f"font-size: 11px; color: var(--text-3); padding-top: 8px;'>"
            f"{period.label}</div>",
            unsafe_allow_html=True,
        )

    # Pull transactions for the selected period
    rows = ctx.db.list_transactions(include_duplicates=False, start=period.start, end=period.end)
    if not rows:
        st.markdown(
            "<div class='ost-panel' style='text-align:center; color: var(--text-3);'>"
            "No transactions in this period.</div>",
            unsafe_allow_html=True,
        )
        return

    txns = _rows_to_transactions(rows)

    # ── KPI strip — with REAL MoM deltas ──────────────────────────────────
    total_spend = sum((-t.amount for t in txns if t.amount < 0), start=Decimal("0"))
    total_income = sum((t.amount for t in txns if t.amount > 0), start=Decimal("0"))
    net = total_income - total_spend
    savings_pct = float(net / total_income * 100) if total_income > 0 else 0.0

    # MoM comparison: previous month relative to period.end (only meaningful for monthly picks)
    is_monthly = picked not in (None, "YTD", "Custom")
    spend_trend = income_trend = net_trend = None
    if is_monthly:
        prev_start, prev_end = previous_month_bounds(period.start)
        prev_spend, prev_income = _totals_for_period(ctx, prev_start, prev_end)
        prev_net = prev_income - prev_spend
        spend_trend = pct_change(float(total_spend), float(prev_spend))
        income_trend = pct_change(float(total_income), float(prev_income))
        net_trend = pct_change(float(net), float(prev_net))

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.markdown(_kpi_card("Net Flow", _fmt_inr(net, sign=True),
                              period.label, PALETTE["green"], trend_pct=net_trend),
                    unsafe_allow_html=True)
    with k2:
        st.markdown(_kpi_card("Total Income", _fmt_inr(total_income),
                              period.label, PALETTE["green"], trend_pct=income_trend),
                    unsafe_allow_html=True)
    with k3:
        st.markdown(_kpi_card("Total Expenses", _fmt_inr(total_spend),
                              period.label, PALETTE["red"],
                              trend_pct=spend_trend, trend_invert=True),
                    unsafe_allow_html=True)
    with k4:
        st.markdown(_kpi_card("Savings Rate", f"{savings_pct:.0f}%",
                              period.label, PALETTE["cyan"]),
                    unsafe_allow_html=True)

    st.markdown("<div style='height: 14px'></div>", unsafe_allow_html=True)

    # ── Category strip (top 6 real categories from data) ─────────────────
    cb = category_breakdown(txns)
    cb_map = {c.category: float(c.total) for c in cb}
    # Top 6 categories by spend, with stable colors
    top_cats = sorted(cb_map.items(), key=lambda kv: kv[1], reverse=True)[:6]
    if not top_cats:
        st.markdown("<div class='ost-panel' style='color: var(--text-3);'>No category data.</div>",
                    unsafe_allow_html=True)
        return

    # Top merchants per category for the subline
    cat_to_merchants: dict[str, list[str]] = defaultdict(list)
    merchant_totals: dict[tuple[str, str], float] = defaultdict(float)
    for t in txns:
        if t.amount >= 0:
            continue
        cat = t.category or "Uncategorized"
        merchant_totals[(cat, _merchant_key(t))] += float(-t.amount)
    for (cat, merch), v in sorted(merchant_totals.items(), key=lambda kv: -kv[1]):
        if merch not in cat_to_merchants[cat]:
            cat_to_merchants[cat].append(merch)

    cat_cols = st.columns(6)
    color_palette_cycle = [PALETTE["red"], PALETTE["green"], PALETTE["yellow"],
                           PALETTE["cyan"], PALETTE["pink"], PALETTE["blue"]]
    for i, (col, (name, amt)) in enumerate(zip(cat_cols, top_cats)):
        color = CATEGORY_COLOR_MAP.get(name, color_palette_cycle[i % len(color_palette_cycle)])
        merchants = cat_to_merchants.get(name, [])
        sub = " · ".join(m.title() for m in merchants[:2]) or "—"
        col.markdown(_cat_card(name.upper(), _fmt_inr(amt), sub, color),
                     unsafe_allow_html=True)

    st.markdown("<div style='height: 18px'></div>", unsafe_allow_html=True)

    # ── Main charts ───────────────────────────────────────────────────────
    chart_col1, chart_col2 = st.columns([3, 2])

    with chart_col1:
        st.markdown(
            f"""
            <div class="ost-panel">
              <div class="ost-panel-title">📊 Monthly Income vs Expenses
                <span class="ost-panel-title-meta">{fy_lbl}</span>
              </div>
            """,
            unsafe_allow_html=True,
        )
        # Build the FY window (April → March) anchored on the period's FY
        fy_start, fy_end = fy_bounds(period.end)
        # Query the full FY for the line chart (zero-fill empties)
        fy_rows = ctx.db.list_transactions(include_duplicates=False, start=fy_start, end=fy_end)
        fy_txns = _rows_to_transactions(fy_rows)
        ms = monthly_spend(fy_txns)
        ms_map = {m.month: m for m in ms}

        rows_chart = []
        cursor = fy_start
        while cursor <= fy_end:
            key = f"{cursor.year:04d}-{cursor.month:02d}"
            m = ms_map.get(key)
            inc = float(m.credit_total) if m else 0.0
            exp = float(-m.debit_total) if m else 0.0
            rows_chart.append({
                "month": cursor.strftime("%b"),
                "income": inc,
                "expense": exp,
                "net": inc - exp,
            })
            # next month
            if cursor.month == 12:
                cursor = cursor.replace(year=cursor.year + 1, month=1)
            else:
                cursor = cursor.replace(month=cursor.month + 1)

        df = pd.DataFrame(rows_chart)
        if HAS_PLOTLY and go is not None:
            fig = go.Figure()
            fig.add_trace(go.Bar(
                x=df["month"], y=df["income"], name="Income (₹)",
                marker_color=PALETTE["green"], width=0.34, offset=-0.18,
            ))
            fig.add_trace(go.Bar(
                x=df["month"], y=df["expense"], name="Expenses (₹)",
                marker_color=PALETTE["red"], width=0.34, offset=0.18,
            ))
            fig.add_trace(go.Scatter(
                x=df["month"], y=df["net"], name="Net Flow",
                mode="lines+markers",
                line=dict(color=PALETTE["text1"], width=2),
                marker=dict(color=PALETTE["text1"], size=6),
            ))
            fig.update_layout(barmode="overlay",
                              legend=dict(orientation="h", y=1.12, x=0.5, xanchor="center"))
            _style_plotly(fig, height=320)
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        else:
            st.bar_chart(df.set_index("month")[["income", "expense"]])
        st.markdown("</div>", unsafe_allow_html=True)

    with chart_col2:
        st.markdown(
            """
            <div class="ost-panel">
              <div class="ost-panel-title">📊 Expense Categories
                <span class="ost-panel-title-meta">Donut</span>
              </div>
            """,
            unsafe_allow_html=True,
        )
        if cb and HAS_PLOTLY:
            cb_df = pd.DataFrame([
                {"category": c.category, "total": float(c.total), "pct": round(c.pct, 1)} for c in cb
            ])
            fig = px.pie(
                cb_df, names="category", values="total", hole=0.62,
                color_discrete_sequence=_PLOTLY_SEQ,
            )
            fig.update_traces(
                textinfo="none",
                marker=dict(line=dict(color=PALETTE["bg"], width=2)),
            )
            fig.update_layout(
                legend=dict(
                    orientation="v",
                    y=0.5, yanchor="middle",
                    x=1.05, xanchor="left",
                    font=dict(size=11, color=PALETTE["text2"]),
                ),
            )
            _style_plotly(fig, height=340, legend=True)
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        st.markdown("</div>", unsafe_allow_html=True)

    # ── Trends & Highlights (real comparisons) ────────────────────────────
    st.markdown(
        """
        <div class="ost-panel">
          <div class="ost-panel-title">📈 Trends &amp; Highlights</div>
        """,
        unsafe_allow_html=True,
    )

    # Growing / shrinking categories: prev-month delta per category
    growing: list[tuple[str, float]] = []
    shrinking: list[tuple[str, float]] = []
    if is_monthly:
        prev_start, prev_end = previous_month_bounds(period.start)
        prev_rows = ctx.db.list_transactions(include_duplicates=False, start=prev_start, end=prev_end)
        prev_txns = _rows_to_transactions(prev_rows)
        prev_cb = {c.category: float(c.total) for c in category_breakdown(prev_txns)}
        for c, curr_v in cb_map.items():
            prev_v = prev_cb.get(c, 0.0)
            delta = curr_v - prev_v
            if delta > 0 and prev_v > 0:
                growing.append((c, delta))
            elif delta < 0 and prev_v > 0:
                shrinking.append((c, delta))
        growing.sort(key=lambda kv: -kv[1])
        shrinking.sort(key=lambda kv: kv[1])

    t1, t2, t3 = st.columns(3)
    with t1:
        st.markdown(
            '<div style="font-family: Geist Mono, monospace; font-size: 10px;'
            ' letter-spacing: 0.14em; text-transform: uppercase;'
            ' color: var(--text-3); margin-bottom: 6px;">Growing Categories</div>',
            unsafe_allow_html=True,
        )
        if not growing:
            st.markdown('<div style="color: var(--text-3); font-size: 13px;">No comparison data</div>',
                        unsafe_allow_html=True)
        else:
            for c, delta in growing[:4]:
                st.markdown(
                    f'<div style="display:flex; justify-content:space-between; padding: 4px 0; font-size: 13px;">'
                    f'<span style="color: var(--text-1);">{c}</span>'
                    f'<span style="color: var(--c-red); font-family: Geist Mono, monospace;">+{_fmt_inr(delta)}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
    with t2:
        st.markdown(
            '<div style="font-family: Geist Mono, monospace; font-size: 10px;'
            ' letter-spacing: 0.14em; text-transform: uppercase;'
            ' color: var(--text-3); margin-bottom: 6px;">Shrinking Categories</div>',
            unsafe_allow_html=True,
        )
        if not shrinking:
            st.markdown('<div style="color: var(--text-3); font-size: 13px;">No comparison data</div>',
                        unsafe_allow_html=True)
        else:
            for c, delta in shrinking[:4]:
                st.markdown(
                    f'<div style="display:flex; justify-content:space-between; padding: 4px 0; font-size: 13px;">'
                    f'<span style="color: var(--text-1);">{c}</span>'
                    f'<span style="color: var(--c-green); font-family: Geist Mono, monospace;">{_fmt_inr(delta)}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
    with t3:
        biggest = max((t for t in txns if t.amount < 0), key=lambda t: -t.amount, default=None)
        freq_map: dict[str, int] = defaultdict(int)
        for t in txns:
            if t.amount < 0:
                freq_map[_merchant_key(t)] += 1
        most_frequent = max(freq_map.items(), key=lambda kv: kv[1], default=("—", 0))
        days = max(1, (period.end - period.start).days + 1)
        avg_daily = float(total_spend) / days

        biggest_merchant = _short_merchant(biggest.description) if biggest else "—"
        most_freq_name = _short_merchant(most_frequent[0]) if most_frequent[0] != "—" else "—"

        st.markdown(
            f"""
            <div style='font-family: Geist Mono, monospace; font-size: 10px;
                       letter-spacing: 0.14em; text-transform: uppercase;
                       color: var(--text-3); margin-bottom: 12px;'>Highlights</div>
            <div style='display: flex; justify-content: space-between; padding: 6px 0;
                        border-bottom: 1px solid var(--border); font-size: 13px;'>
              <span style='color: var(--text-2);'>Biggest Txn</span>
              <span style='color: var(--c-red); font-family: Geist Mono, monospace;'>
                {_fmt_inr(-(biggest.amount if biggest else 0))} ({biggest_merchant})
              </span>
            </div>
            <div style='display: flex; justify-content: space-between; padding: 6px 0;
                        border-bottom: 1px solid var(--border); font-size: 13px;'>
              <span style='color: var(--text-2);'>Most Frequent</span>
              <span style='color: var(--c-yellow); font-family: Geist Mono, monospace;'>
                {most_freq_name} ({most_frequent[1]}x)
              </span>
            </div>
            <div style='display: flex; justify-content: space-between; padding: 6px 0; font-size: 13px;'>
              <span style='color: var(--text-2);'>Avg Daily Spend</span>
              <span style='color: var(--c-yellow); font-family: Geist Mono, monospace;'>
                {_fmt_inr(avg_daily)}
              </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.markdown("</div>", unsafe_allow_html=True)

    # ── Live Transaction Feed + Category Breakdown ───────────────────────
    f1, f2 = st.columns([3, 2])
    with f1:
        st.markdown(
            f"""
            <div class="ost-panel">
              <div class="ost-panel-title">⚡ Live Transaction Feed
                <span class="ost-panel-title-meta">{len(txns)} total</span>
              </div>
            """,
            unsafe_allow_html=True,
        )
        recent = sorted(txns, key=lambda t: (t.txn_date, t.id), reverse=True)[:12]
        rows_html = ""
        for t in recent:
            color = "var(--c-red)" if t.amount < 0 else "var(--c-green)"
            sign = "" if t.amount < 0 else "+"
            cat = (t.category or "Uncategorized")[:18]
            rows_html += f"""
            <div style='display: flex; justify-content: space-between; align-items: center;
                        padding: 9px 0; border-bottom: 1px solid var(--border); font-size: 13px;'>
              <div style='flex: 1; min-width: 0;'>
                <div style='color: var(--text-1); overflow: hidden; text-overflow: ellipsis;
                            white-space: nowrap;'>{_short_merchant(t.description) or t.description[:40]}</div>
                <div style='color: var(--text-3); font-size: 11px;
                            font-family: Geist Mono, monospace; margin-top: 2px;'>
                  {t.txn_date.strftime('%b %d')} · {cat}
                </div>
              </div>
              <div style='color: {color}; font-family: Geist Mono, monospace;
                          font-weight: 500;'>{sign}{_fmt_inr(t.amount)}</div>
            </div>
            """
        st.markdown(rows_html, unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    with f2:
        st.markdown(
            """
            <div class="ost-panel">
              <div class="ost-panel-title">📂 Category Breakdown
                <span class="ost-panel-title-meta">Full breakdown</span>
              </div>
            """,
            unsafe_allow_html=True,
        )
        rows_html = ""
        for c in cb[:8]:
            color = CATEGORY_COLOR_MAP.get(c.category, PALETTE["text3"])
            n = sum(1 for t in txns if (t.category or "Uncategorized") == c.category)
            rows_html += f"""
            <div style='display: flex; justify-content: space-between; align-items: center;
                        padding: 8px 0; border-bottom: 1px solid var(--border); font-size: 13px;'>
              <div style='display: flex; align-items: center; gap: 10px;'>
                <span style='width: 8px; height: 8px; border-radius: 50%;
                             background: {color}; display: inline-block;'></span>
                <span style='color: var(--text-1);'>{c.category}</span>
              </div>
              <div style='display: flex; gap: 14px; font-family: Geist Mono, monospace;'>
                <span style='color: var(--text-3);'>{c.pct:.0f}% · {n} txn</span>
                <span style='color: {color}; font-weight: 500;'>{_fmt_inr(c.total)}</span>
              </div>
            </div>
            """
        st.markdown(rows_html, unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)
