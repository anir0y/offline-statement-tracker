from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from ..demo_seed import seed as seed_demo
from ..services import AppContext, ingest_and_persist, recategorize, reconcile_dedup


def _pikepdf_available() -> bool:
    try:
        import pikepdf  # noqa: F401, PLC0415
        return True
    except ImportError:
        return False


def render(ctx: AppContext) -> None:
    st.markdown("# Intake")
    st.markdown("<div class='ost-hairline'></div>", unsafe_allow_html=True)

    # --- demo-data quick start ---------------------------------------------
    with st.container(border=True):
        st.markdown("**No statements yet? Load demo data**")
        st.caption("Seeds the DB with 34 transactions across 7 fixture statements (5 banks + 2 credit cards). Safe to clear later.")
        if st.button("Load demo data", type="secondary"):
            with st.spinner("Seeding demo transactions…"):
                stats = seed_demo(ctx.db, ctx.user)
            n_cat = recategorize(ctx)
            st.session_state._seed_summary = (
                f"Seeded {stats['inserted']} transactions · "
                f"{stats['dedup_flagged']} dedup flags · {n_cat} categorized."
            )
            st.toast("Demo data loaded. Sidebar + dashboard refreshed.", icon="✅")
            st.rerun()

        summary = st.session_state.pop("_seed_summary", None)
        if summary:
            st.success(summary)

    st.divider()

    # --- real PDF upload ---------------------------------------------------
    if not _pikepdf_available():
        st.warning(
            "PDF upload needs `pikepdf` and `pdfplumber`. Install them with "
            "`pip install pikepdf pdfplumber` (network required). "
            "You can still explore the app with **Load demo data** above."
        )
        st.stop()

    st.markdown("**Upload PDF statements**")
    st.caption("Passwords resolve from `config/pass.conf`.")

    files = st.file_uploader(
        "Select one or more PDF statements",
        type=["pdf"],
        accept_multiple_files=True,
    )

    if files and st.button("Ingest", type="primary"):
        progress = st.progress(0.0, "Starting…")
        summary_rows = []
        for i, f in enumerate(files, start=1):
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(f.read())
                tmp_path = Path(tmp.name)
            try:
                result = ingest_and_persist(ctx, tmp_path)
                summary_rows.append({
                    "file": f.name,
                    "bank": result.bank,
                    "last4": result.last4 or "—",
                    "txns": len(result.transactions),
                    "status": "OK",
                })
            except Exception as e:  # noqa: BLE001
                summary_rows.append({
                    "file": f.name, "bank": "—", "last4": "—", "txns": 0,
                    "status": f"ERROR: {e}",
                })
            finally:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            progress.progress(i / len(files), f"Processed {i}/{len(files)}")

        st.subheader("Ingest summary")
        st.dataframe(summary_rows, use_container_width=True, hide_index=True)

        with st.spinner("Categorizing transactions…"):
            n_cat = recategorize(ctx)
        with st.spinner("Detecting duplicates…"):
            n_dups = reconcile_dedup(ctx)
        st.session_state._seed_summary = f"Ingested · categorized {n_cat} rows · flagged {n_dups} duplicates."
        st.rerun()

    # --- history ------------------------------------------------------------
    st.divider()
    st.markdown("**Previously uploaded**")
    history = ctx.db.list_statements()
    if not history:
        st.caption("Nothing uploaded yet.")
    else:
        df = pd.DataFrame(history)
        df = df[["filename", "bank", "last4", "txn_count", "uploaded_at"]]
        st.dataframe(df, use_container_width=True, hide_index=True)
