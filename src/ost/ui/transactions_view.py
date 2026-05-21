from __future__ import annotations

from decimal import Decimal

import pandas as pd
import streamlit as st

from ..services import AppContext


def _fmt_amount(value) -> str:
    n = Decimal(str(value))
    sign = "-" if n < 0 else ""
    n = abs(n).quantize(Decimal("0.01"))
    return f"{sign}₹{n:,.2f}"


def render(ctx: AppContext) -> None:
    st.markdown("# Register")
    st.markdown("<div class='ost-hairline'></div>", unsafe_allow_html=True)

    col1, col2, col3 = st.columns([3, 1, 1])
    with col1:
        q = st.text_input("Search description / reference / UTR", placeholder="e.g. zomato, UTR123, ATW")
    with col2:
        include_dups = st.toggle("Show duplicates", value=False)
    with col3:
        only_debits = st.toggle("Debits only", value=False)

    rows = ctx.db.list_transactions(include_duplicates=include_dups)
    if not rows:
        st.info("No transactions yet. Upload statements or load demo data on the Upload tab.")
        return

    if q:
        ql = q.lower()
        rows = [
            r for r in rows
            if ql in (r.get("description") or "").lower()
            or ql in (r.get("reference") or "").lower()
            or ql in (r.get("utr") or "").lower()
        ]
    if only_debits:
        rows = [r for r in rows if r["amount"] < 0]

    if not rows:
        st.info("No transactions match the current filters.")
        return

    df = pd.DataFrame([
        {
            "date": r["txn_date"].isoformat() if hasattr(r["txn_date"], "isoformat") else r["txn_date"],
            "account": r["account_id"],
            "description": (r["description"] or "")[:80],
            "amount": _fmt_amount(r["amount"]),
            "category": r.get("category") or "",
            "ref": r.get("reference") or "",
            "utr": r.get("utr") or "",
            "duplicate": "✓" if r.get("is_duplicate") else "",
            "dedup_reason": r.get("dedup_reason") or "",
        }
        for r in rows
    ])
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption(
        f"{len(df):,} rows · "
        f"{'duplicates shown' if include_dups else 'duplicates hidden'}"
        f"{' · debits only' if only_debits else ''}"
    )
