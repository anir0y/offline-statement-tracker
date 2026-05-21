"""Theming for the Expense Tracker dashboard.

Modern fintech aesthetic — dark base, vibrant color-coded accents,
left-rail sidebar nav, KPI cards with colored top borders, dense layout.
"""
from __future__ import annotations

import streamlit as st


_CSS = r"""
@import url('https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600;700&family=Geist+Mono:wght@400;500;600&display=swap');
@import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:opsz,wght,FILL,GRAD@24,400,0,0&display=swap');

:root {
    --bg-base:   #0a0a0d;
    --bg-elev:   #111118;
    --bg-card:   #16161f;
    --bg-hover:  #1d1d28;
    --border:    rgba(255, 255, 255, 0.06);
    --border-hi: rgba(255, 255, 255, 0.10);

    --text-1:    #ffffff;
    --text-2:    #b4b4c0;
    --text-3:    #6b6b78;
    --text-4:    #4a4a55;

    --c-green:   #10b981;
    --c-red:     #ef4444;
    --c-cyan:    #22d3ee;
    --c-yellow:  #facc15;
    --c-pink:    #f472b6;
    --c-blue:    #3b82f6;
    --c-purple:  #a855f7;
    --c-orange:  #fb923c;
    --c-rose:    #fb7185;

    --radius:    12px;
    --radius-sm: 8px;
    --radius-pill: 999px;
}

html, body, .stApp,
.stApp [class*="st-"], .stApp [class*="css-"] {
    background-color: var(--bg-base) !important;
}

/* ===== Typography ===== */
html, body, .stApp, .stApp *,
[data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] *,
[data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] *,
[data-baseweb="select"], [data-baseweb="input"], [data-baseweb="tab"],
button, input, select, textarea {
    font-family: 'Geist', 'Inter', system-ui, -apple-system, sans-serif !important;
    font-feature-settings: 'cv11', 'ss01';
}
.stApp {
    color: var(--text-1);
    font-weight: 400;
}
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5,
[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3 {
    font-family: 'Geist', system-ui, sans-serif !important;
    font-weight: 600;
    color: var(--text-1);
    letter-spacing: -0.02em;
    margin: 0;
}

/* Keep Material icons readable */
[data-testid="stIconMaterial"],
[data-testid="stIconMaterial"] *,
.material-symbols-outlined {
    font-family: 'Material Symbols Outlined' !important;
    font-feature-settings: 'liga' !important;
    text-transform: none !important;
    letter-spacing: normal !important;
    color: var(--text-2);
}

/* ===== Sidebar (the left rail) ===== */
section[data-testid="stSidebar"] {
    background: var(--bg-elev) !important;
    border-right: 1px solid var(--border);
    transform: none !important;
    visibility: visible !important;
    min-width: 240px !important;
    width: 240px !important;
}
section[data-testid="stSidebar"] > div:first-child {
    padding: 28px 16px 24px !important;
    background: var(--bg-elev) !important;
}
[data-testid="stSidebar"] hr {
    border: none;
    border-top: 1px solid var(--border);
    margin: 18px 0 !important;
}

/* Brand block in sidebar */
.ost-brand-row {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 28px;
}
.ost-brand-logo {
    width: 32px; height: 32px;
    border-radius: 8px;
    background: linear-gradient(135deg, var(--c-cyan) 0%, var(--c-blue) 100%);
    display: flex; align-items: center; justify-content: center;
    color: white;
    font-family: 'Geist Mono', monospace;
    font-weight: 700;
    font-size: 14px;
}
.ost-brand-text { line-height: 1.1; }
.ost-brand-name {
    font-size: 14px; font-weight: 600; color: var(--text-1);
}
.ost-brand-sub {
    font-size: 11px; color: var(--text-3); margin-top: 2px;
}

/* Section labels in sidebar */
.ost-nav-label, .ost-stats-label {
    font-family: 'Geist Mono', monospace;
    font-size: 10px;
    color: var(--text-3);
    letter-spacing: 0.12em;
    text-transform: uppercase;
    margin: 4px 0 8px 4px;
}

/* Custom nav (rendered as Streamlit radio under the hood) */
[data-testid="stSidebar"] [role="radiogroup"] {
    gap: 2px !important;
    flex-direction: column !important;
}
[data-testid="stSidebar"] [role="radiogroup"] > label {
    margin: 0 !important;
    padding: 9px 10px !important;
    border-radius: 8px !important;
    background: transparent !important;
    cursor: pointer;
    transition: background 0.15s ease;
    border: none !important;
}
[data-testid="stSidebar"] [role="radiogroup"] > label:hover {
    background: var(--bg-hover) !important;
}
[data-testid="stSidebar"] [role="radiogroup"] > label[data-checked="true"],
[data-testid="stSidebar"] [role="radiogroup"] > label:has(input:checked) {
    background: var(--bg-hover) !important;
}
[data-testid="stSidebar"] [role="radiogroup"] > label > div:first-child {
    display: none !important;  /* hide native radio dot */
}
[data-testid="stSidebar"] [role="radiogroup"] > label p,
[data-testid="stSidebar"] [role="radiogroup"] > label > div {
    color: var(--text-2) !important;
    font-size: 13.5px !important;
    font-weight: 500 !important;
}
[data-testid="stSidebar"] [role="radiogroup"] > label:has(input:checked) p {
    color: var(--text-1) !important;
}

/* QUICK STATS cards in sidebar */
.ost-stat {
    padding: 12px 14px;
    margin-bottom: 8px;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
}
.ost-stat-label {
    font-family: 'Geist Mono', monospace;
    font-size: 9px;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--text-3);
    margin-bottom: 6px;
}
.ost-stat-value {
    font-size: 18px;
    font-weight: 600;
    font-family: 'Geist Mono', monospace;
    letter-spacing: -0.01em;
}
.ost-stat-sub {
    font-size: 11px;
    color: var(--text-3);
    margin-top: 3px;
}

/* ===== Header bar at top of main pane ===== */
.ost-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: 18px;
    border-bottom: 1px solid var(--border);
    margin: -10px 0 22px 0;
}
.ost-header-title {
    font-size: 22px;
    font-weight: 600;
    color: var(--text-1);
    letter-spacing: -0.02em;
    line-height: 1.1;
}
.ost-header-sub {
    font-size: 12px;
    color: var(--text-3);
    margin-top: 4px;
    font-family: 'Geist Mono', monospace;
}
.ost-header-actions {
    display: flex;
    gap: 8px;
    align-items: center;
}
.ost-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 12px;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius-pill);
    font-size: 12px;
    color: var(--text-2);
    font-weight: 500;
}
.ost-pill-dot {
    width: 6px; height: 6px;
    border-radius: 50%;
    background: var(--c-green);
    box-shadow: 0 0 6px var(--c-green);
}
.ost-pill-dot.off { background: var(--text-3); box-shadow: none; }
.ost-btn {
    padding: 7px 16px;
    border-radius: var(--radius-pill);
    border: 1px solid var(--border-hi);
    background: var(--bg-card);
    color: var(--text-1);
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
}
.ost-btn-primary {
    background: var(--text-1);
    color: var(--bg-base);
    border-color: var(--text-1);
}

/* ===== Timeline strip (segmented control == st.button_group) ===== */
.stButtonGroup {
    background: var(--bg-card) !important;
    border: 1px solid var(--border) !important;
    border-radius: var(--radius-pill) !important;
    padding: 4px !important;
    display: inline-flex !important;
    gap: 0 !important;
}
.stButtonGroup > div, .stButtonGroup [data-testid="stButtonGroup"] {
    gap: 0 !important;
}
.stButtonGroup button {
    font-family: 'Geist', sans-serif !important;
    font-size: 12px !important;
    font-weight: 500 !important;
    color: var(--text-2) !important;
    background: transparent !important;
    border: none !important;
    border-radius: var(--radius-pill) !important;
    padding: 6px 14px !important;
    transition: all 0.15s ease;
}
.stButtonGroup button:hover {
    color: var(--text-1) !important;
    background: var(--bg-hover) !important;
}
/* Streamlit marks the active segmented-control button with
   kind="segmented_controlActive" and data-testid="stBaseButton-segmented_controlActive". */
/* Active timeline pill: keep dark bg but add a strong green underline +
   slight elevated surface. Streamlit's text rendering on a white pill is
   unreliable due to internal overflow clipping, so we use the accent
   underline pattern instead — clear & reads as "selected". */
.stButtonGroup button[kind="segmented_controlActive"],
.stButtonGroup [data-testid="stBaseButton-segmented_controlActive"] {
    background: var(--bg-hover) !important;
    color: var(--c-green) !important;
    border: none !important;
    position: relative !important;
}
.stButtonGroup button[kind="segmented_controlActive"]::after {
    content: '';
    position: absolute;
    left: 25%; right: 25%; bottom: 1px;
    height: 2px;
    background: var(--c-green);
    border-radius: 2px;
}
.stButtonGroup button[kind="segmented_controlActive"] *,
.stButtonGroup button[kind="segmented_controlActive"] p {
    color: var(--c-green) !important;
    font-weight: 600 !important;
}
.stButtonGroup button[kind="segmented_control"] *,
.stButtonGroup button[kind="segmented_control"] p {
    color: var(--text-2) !important;
}
.stButtonGroup button[kind="segmented_control"]:hover *,
.stButtonGroup button[kind="segmented_control"]:hover p {
    color: var(--text-1) !important;
}
.stButtonGroup button {
    min-height: 32px !important;
}
/* Also handle nav radio buttons in sidebar that use stBaseButton */
[data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {
    background: var(--bg-hover) !important;
    color: var(--text-1) !important;
}

/* ===== KPI card ===== */
.ost-kpi {
    padding: 20px;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    position: relative;
    overflow: hidden;
    height: 100%;
    min-height: 130px;
}
.ost-kpi::before {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
    background: var(--kpi-color, var(--c-green));
}
.ost-kpi-label {
    font-family: 'Geist Mono', monospace;
    font-size: 10px;
    color: var(--text-3);
    letter-spacing: 0.14em;
    text-transform: uppercase;
    margin-bottom: 14px;
}
.ost-kpi-value {
    font-family: 'Geist', sans-serif;
    font-size: 30px;
    font-weight: 600;
    color: var(--kpi-color, var(--text-1));
    letter-spacing: -0.02em;
    line-height: 1;
}
.ost-kpi-sub {
    font-size: 12px;
    color: var(--text-3);
    margin-top: 10px;
    font-family: 'Geist Mono', monospace;
}
.ost-kpi-trend {
    display: inline-block;
    padding: 4px 10px;
    margin-top: 12px;
    background: rgba(16, 185, 129, 0.12);
    color: var(--c-green);
    border-radius: var(--radius-pill);
    font-family: 'Geist Mono', monospace;
    font-size: 11px;
    font-weight: 500;
}
.ost-kpi-trend.down {
    background: rgba(239, 68, 68, 0.12);
    color: var(--c-red);
}

/* Category cards (smaller variant) */
.ost-cat {
    padding: 14px 16px;
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    position: relative;
    overflow: hidden;
    height: 100%;
    min-height: 92px;
}
.ost-cat::before {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
    background: var(--cat-color, var(--c-blue));
}
.ost-cat-label {
    font-family: 'Geist Mono', monospace;
    font-size: 10px;
    color: var(--text-3);
    letter-spacing: 0.12em;
    text-transform: uppercase;
}
.ost-cat-value {
    font-size: 22px;
    font-weight: 600;
    color: var(--text-1);
    margin-top: 6px;
    letter-spacing: -0.01em;
    font-family: 'Geist', sans-serif;
}
.ost-cat-sub {
    font-size: 11px;
    color: var(--text-3);
    margin-top: 4px;
}

/* Generic panel/card */
.ost-panel {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 20px;
    margin-bottom: 16px;
}
.ost-panel-title {
    font-size: 14px;
    font-weight: 600;
    color: var(--text-1);
    margin-bottom: 14px;
    display: flex;
    align-items: center;
    gap: 8px;
}
.ost-panel-title-meta {
    font-family: 'Geist Mono', monospace;
    font-size: 11px;
    color: var(--text-3);
    font-weight: 400;
    margin-left: auto;
}

/* ===== Buttons, inputs ===== */
.stButton > button {
    background: var(--bg-card);
    color: var(--text-1);
    border: 1px solid var(--border-hi);
    border-radius: var(--radius-pill);
    font-family: 'Geist', sans-serif;
    font-size: 12px;
    font-weight: 500;
    padding: 7px 18px;
    transition: background 0.15s ease;
}
.stButton > button:hover {
    background: var(--bg-hover);
    border-color: var(--text-3);
}
.stButton > button[kind="primary"] {
    background: var(--text-1);
    color: var(--bg-base);
    border-color: var(--text-1);
}
.stTextInput input, .stNumberInput input, .stDateInput input,
[data-baseweb="select"] > div, [data-baseweb="input"] > div {
    background: var(--bg-card) !important;
    border: 1px solid var(--border) !important;
    border-radius: var(--radius-sm) !important;
    color: var(--text-1) !important;
}
label {
    color: var(--text-3) !important;
    font-family: 'Geist Mono', monospace !important;
    font-size: 10px !important;
    letter-spacing: 0.14em !important;
    text-transform: uppercase !important;
}
[data-baseweb="tag"] {
    background: var(--bg-hover) !important;
    border: 1px solid var(--border) !important;
    color: var(--text-2) !important;
    border-radius: var(--radius-sm) !important;
    font-size: 11px !important;
}

/* Toggles */
[data-baseweb="checkbox"] div[role="checkbox"][aria-checked="true"] {
    background: var(--c-green) !important;
    border-color: var(--c-green) !important;
}
[data-baseweb="checkbox"] span[data-baseweb="thumb"] {
    background: var(--text-1) !important;
}

/* Expanders */
[data-testid="stExpander"] {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm) !important;
}

/* Dataframe */
[data-testid="stDataFrame"] {
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow: hidden;
    background: var(--bg-card);
}
[data-testid="stDataFrame"] [role="grid"] {
    font-family: 'Geist Mono', monospace !important;
    font-size: 12px !important;
    background: var(--bg-card) !important;
}

/* Chat */
.stChatMessage {
    background: var(--bg-card) !important;
    border: 1px solid var(--border) !important;
    border-radius: var(--radius) !important;
}
[data-testid="stChatInput"] textarea {
    background: var(--bg-card) !important;
    border: 1px solid var(--border) !important;
    border-radius: var(--radius-pill) !important;
    color: var(--text-1) !important;
    font-family: 'Geist', sans-serif !important;
}

/* Streamlit chrome to hide */
header[data-testid="stHeader"] { background: transparent; height: 0; }
footer { visibility: hidden; }
[data-testid="stToolbar"], [data-testid="stDeployButton"],
[data-testid="stMainMenu"], [data-testid="stStatusWidget"] { display: none !important; }

/* Hide the in-sidebar collapse arrow chrome */
[data-testid="stSidebarCollapseButton"] { display: none !important; }

/* ===== Plotly chart cleanup ===== */
.js-plotly-plot .gtitle,
.js-plotly-plot .g-gtitle { display: none !important; }
.js-plotly-plot text { fill: var(--text-2); }

/* ===== Bottom status bar ===== */
.ost-statusbar {
    position: fixed;
    bottom: 0; left: 0; right: 0;
    height: 28px;
    background: var(--bg-elev);
    border-top: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 18px;
    font-family: 'Geist Mono', monospace;
    font-size: 10.5px;
    color: var(--text-3);
    z-index: 1000;
}
.ost-statusbar-left, .ost-statusbar-right {
    display: flex; align-items: center; gap: 16px;
}
.ost-statusbar .live-dot {
    display: inline-block; width: 6px; height: 6px; border-radius: 50%;
    background: var(--c-green); margin-right: 6px;
    box-shadow: 0 0 6px var(--c-green);
}
.ost-statusbar strong { color: var(--text-2); font-weight: 500; }

/* Add bottom padding so the status bar doesn't cover content */
.stApp [data-testid="stAppViewContainer"] > section.main {
    padding-bottom: 40px;
}

/* Animations */
@keyframes ost-pop {
    from { opacity: 0; transform: translateY(4px); }
    to { opacity: 1; transform: translateY(0); }
}
.ost-kpi, .ost-cat, .ost-panel { animation: ost-pop 280ms cubic-bezier(0.2,0.7,0.2,1) both; }

/* Scrollbars */
::-webkit-scrollbar { width: 8px; height: 8px; }
::-webkit-scrollbar-track { background: var(--bg-base); }
::-webkit-scrollbar-thumb { background: var(--bg-hover); border-radius: 4px; }
"""


def apply() -> None:
    st.markdown(f"<style>{_CSS}</style>", unsafe_allow_html=True)


# Color palette exposed for plotly etc.
PALETTE = {
    "bg": "#0a0a0d",
    "card": "#16161f",
    "text1": "#ffffff",
    "text2": "#b4b4c0",
    "text3": "#6b6b78",
    "border": "rgba(255, 255, 255, 0.08)",
    "green": "#10b981",
    "red": "#ef4444",
    "cyan": "#22d3ee",
    "yellow": "#facc15",
    "pink": "#f472b6",
    "blue": "#3b82f6",
    "purple": "#a855f7",
    "orange": "#fb923c",
    "rose": "#fb7185",
}

DONUT_SEQUENCE = [
    "#10b981",   # green — Transfer-In
    "#a855f7",   # purple — BNPL
    "#3b82f6",   # blue — Investment
    "#22d3ee",   # cyan — Shopping
    "#ef4444",   # red — Food Delivery
    "#6b6b78",   # grey — Other
    "#f472b6",   # pink — Other-Income
    "#facc15",   # yellow — Insurance
    "#fb923c",   # orange — Telecom
    "#fb7185",   # rose — Utilities
]
