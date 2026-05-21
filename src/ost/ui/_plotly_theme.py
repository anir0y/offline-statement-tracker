"""Plotly figure styling for the fintech dashboard."""
from __future__ import annotations

from ._theme import DONUT_SEQUENCE, PALETTE

BG = PALETTE["bg"]
CARD = PALETTE["card"]
TEXT_1 = PALETTE["text1"]
TEXT_2 = PALETTE["text2"]
TEXT_3 = PALETTE["text3"]
LINE = PALETTE["border"]
GREEN = PALETTE["green"]
RED = PALETTE["red"]

SEQUENCE = DONUT_SEQUENCE


def style(fig, *, height: int | None = None, legend: bool = True, transparent: bool = True):
    """Apply the theme to a plotly figure in place and return it."""
    bg = "rgba(0,0,0,0)" if transparent else BG
    fig.update_layout(
        title=None,
        paper_bgcolor=bg,
        plot_bgcolor=bg,
        font=dict(family="Geist, system-ui, sans-serif", color=TEXT_2, size=12),
        title_font=dict(family="Geist, system-ui, sans-serif", color=TEXT_1, size=14),
        colorway=SEQUENCE,
        margin=dict(l=10, r=10, t=8, b=24),
        showlegend=legend,
        legend=dict(
            font=dict(family="Geist, sans-serif", size=11, color=TEXT_2),
            bgcolor="rgba(0,0,0,0)",
            bordercolor="rgba(0,0,0,0)",
            orientation="v",
        ),
        hoverlabel=dict(
            bgcolor=CARD,
            bordercolor=PALETTE["green"],
            font=dict(family="Geist Mono, monospace", color=TEXT_1, size=11),
        ),
        xaxis=dict(
            gridcolor=LINE,
            zerolinecolor=LINE,
            tickfont=dict(family="Geist Mono, monospace", color=TEXT_3, size=10),
            title_font=dict(color=TEXT_3, size=11),
            showline=False,
        ),
        yaxis=dict(
            gridcolor=LINE,
            zerolinecolor=LINE,
            tickfont=dict(family="Geist Mono, monospace", color=TEXT_3, size=10),
            title_font=dict(color=TEXT_3, size=11),
            showline=False,
        ),
    )
    if height:
        fig.update_layout(height=height)
    fig.update_traces(marker=dict(line=dict(width=0)), selector=dict(type="bar"))
    return fig
