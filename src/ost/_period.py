"""Helpers for fiscal-year labels and period math (Indian FY: Apr–Mar)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    label: str          # e.g. "May FY 2026-27", "YTD FY 2024-25"
    fy_label: str       # e.g. "FY 2024-25"


def fy_for_date(d: date) -> tuple[int, int]:
    """Return (fy_start_year, fy_end_year_short) for an Indian financial year."""
    if d.month >= 4:
        return d.year, (d.year + 1) % 100
    return d.year - 1, d.year % 100


def fy_label_for_date(d: date) -> str:
    s, e = fy_for_date(d)
    return f"FY {s}-{e:02d}"


def fy_bounds(d: date) -> tuple[date, date]:
    """Return (april_1, march_31) for the FY containing d."""
    s, _ = fy_for_date(d)
    return date(s, 4, 1), date(s + 1, 3, 31)


def month_bounds(d: date) -> tuple[date, date]:
    """Return (first_of_month, last_of_month) for d."""
    start = d.replace(day=1)
    if d.month == 12:
        end = date(d.year, 12, 31)
    else:
        end = (date(d.year, d.month + 1, 1) - timedelta(days=1))
    return start, end


def previous_month_bounds(d: date) -> tuple[date, date]:
    first_of_this = d.replace(day=1)
    last_of_prev = first_of_this - timedelta(days=1)
    return month_bounds(last_of_prev)


def resolve_timeline(picked: str | None, *, anchor: date, data_min: date, data_max: date) -> Period:
    """Convert a timeline-pill selection to a concrete (start, end, label).

    Anchor is typically `data_max` (the most recent date with data).
    """
    fy_start, fy_end = fy_bounds(anchor)
    fy_lbl = fy_label_for_date(anchor)

    if picked is None or picked == "YTD":
        # YTD inside the FY containing anchor → fy_start to anchor (clamped to data range)
        start = max(fy_start, data_min)
        end = min(anchor, data_max)
        return Period(start, end, f"YTD {fy_lbl}", fy_lbl)

    if picked == "Custom":
        return Period(data_min, data_max, f"All time {fy_lbl}", fy_lbl)

    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
             "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    try:
        month_idx = months.index(picked) + 1
    except ValueError:
        return resolve_timeline("YTD", anchor=anchor, data_min=data_min, data_max=data_max)

    # Pick a year that gives us a window overlapping the data.
    # Prefer the latest year in the data that contains this month.
    candidates = []
    for y in range(data_max.year, data_min.year - 1, -1):
        candidates.append(date(y, month_idx, 1))
    chosen = None
    for c in candidates:
        s, e = month_bounds(c)
        if e >= data_min and s <= data_max:
            chosen = c
            break
    if chosen is None:
        chosen = candidates[0]
    s, e = month_bounds(chosen)
    s = max(s, data_min)
    e = min(e, data_max)
    return Period(s, e, f"{picked} {fy_label_for_date(chosen)}", fy_label_for_date(chosen))


def pct_change(curr: float, prev: float) -> float | None:
    """Return signed percentage change. None if no comparison possible."""
    if prev == 0:
        return None
    return (curr - prev) / abs(prev) * 100.0
