from __future__ import annotations

import os
from typing import Iterable

import streamlit as st

from ..analytics import category_breakdown, monthly_spend, top_merchants
from ..llm.factory import PROVIDER_NAMES, get_provider
from ..models import Transaction
from ..services import AppContext


def _provider_label(name: str) -> tuple[str, bool]:
    """Return (display label, available?)."""
    if name == "claude":
        avail = bool(os.environ.get("ANTHROPIC_API_KEY"))
        return ("Claude", avail)
    if name == "gemini":
        avail = bool(os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY"))
        return ("Gemini", avail)
    if name == "ollama":
        return (f"Ollama  ·  {os.environ.get('OLLAMA_HOST', 'localhost:11434').replace('http://','')}", True)
    return (name.title(), False)


def _build_grounding(txns: list[Transaction], *, include_raw: bool) -> str:
    months = monthly_spend(txns)
    cat = category_breakdown(txns)
    top = top_merchants(txns, n=10)

    lines = ["# Financial summary (anonymized)\n"]
    if months:
        lines.append("## Last few months")
        for m in months[-6:]:
            lines.append(f"- {m.month}: spend ₹{-m.debit_total:,.0f} · credits ₹{m.credit_total:,.0f} · net ₹{m.net:,.0f}")
    if cat:
        lines.append("\n## Spend by category")
        for c in cat[:10]:
            lines.append(f"- {c.category}: ₹{c.total:,.0f} ({c.pct:.1f}%)")
    if top:
        lines.append("\n## Top merchants")
        for m in top:
            lines.append(f"- {m.merchant}: ₹{m.total:,.0f} ({m.txn_count} txns)")
    if include_raw:
        lines.append("\n## Raw transactions")
        for t in txns:
            lines.append(f"- {t.txn_date} · {t.account_id} · {t.amount} · {t.description[:60]}")
    return "\n".join(lines)


def _rows_to_transactions(rows: Iterable[dict]) -> list[Transaction]:
    out: list[Transaction] = []
    for r in rows:
        out.append(Transaction(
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
        ))
    return out


SUGGESTED_PROMPTS = [
    "Where did I spend the most this period?",
    "Which subscriptions am I paying for?",
    "How does my spend break down by category?",
    "Any unusual debits worth flagging?",
]


def render(ctx: AppContext) -> None:
    st.markdown("# Conversation")
    st.markdown("<div class='ost-hairline'></div>", unsafe_allow_html=True)

    labels = []
    label_map: dict[str, str] = {}
    default_name = os.environ.get("OST_LLM_PROVIDER")
    for n in PROVIDER_NAMES:
        lbl, avail = _provider_label(n)
        if not avail:
            lbl += "  ·  key missing"
        labels.append(lbl)
        label_map[lbl] = n
        if default_name is None and avail:
            default_name = n
    # Ensure default_name is actually one we have a label for
    if default_name not in PROVIDER_NAMES:
        default_name = next((n for n in PROVIDER_NAMES if _provider_label(n)[1]), PROVIDER_NAMES[0])

    default_label = next((l for l, n in label_map.items() if n == default_name), labels[0])
    col1, col2 = st.columns([3, 1])
    with col1:
        picked = st.segmented_control(
            "Provider",
            options=labels,
            default=default_label,
            label_visibility="visible",
        )
    with col2:
        if st.button("Reset conversation"):
            st.session_state.chat_history = []
            st.rerun()

    if picked is None:
        st.stop()
    provider_name = label_map[picked]

    include_raw = st.toggle(
        "Send full transaction list",
        value=False,
        help="OFF by default — only aggregated summaries leave the machine.",
    )

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    rows = ctx.db.list_transactions(include_duplicates=False)
    if not rows:
        st.info("No data yet. Load demo data or upload statements on the Upload tab first.")
        return
    txns = _rows_to_transactions(rows)
    grounding = _build_grounding(txns, include_raw=include_raw)

    with st.expander("Context sent to the model", expanded=False):
        st.markdown(
            f"<pre style='font-family:JetBrains Mono,monospace; font-size:0.78rem; "
            f"color:#C9BFA8; white-space:pre-wrap; line-height:1.5;'>{grounding[:6000]}"
            f"{'…' if len(grounding) > 6000 else ''}</pre>",
            unsafe_allow_html=True,
        )

    if not st.session_state.chat_history:
        st.markdown("<div class='stCaption'>Suggested starters</div>", unsafe_allow_html=True)
        cols = st.columns(2)
        for i, p in enumerate(SUGGESTED_PROMPTS):
            if cols[i % 2].button(p, key=f"prompt_{i}"):
                st.session_state._pending_prompt = p
                st.rerun()

    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    prompt = st.chat_input("Ask anything about your spend…")
    if not prompt and st.session_state.get("_pending_prompt"):
        prompt = st.session_state.pop("_pending_prompt")

    if not prompt:
        return

    st.session_state.chat_history.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    try:
        provider = get_provider(provider_name)
        messages = [
            {"role": "system",
             "content": "You are a personal-finance assistant. Use the user's summary below to answer. Be concise, surface numbers, and never invent data not present in the summary.\n\n" + grounding},
            *st.session_state.chat_history,
        ]
        with st.chat_message("assistant"):
            with st.spinner(f"Asking {provider_name}…"):
                reply = provider.chat(messages, temperature=0.2)
            st.markdown(reply)
            st.session_state.chat_history.append({"role": "assistant", "content": reply})
    except Exception as e:  # noqa: BLE001
        st.error(f"Provider error: {e}")
