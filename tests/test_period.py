from datetime import date

from ost._period import (
    fy_bounds,
    fy_for_date,
    fy_label_for_date,
    month_bounds,
    pct_change,
    previous_month_bounds,
    resolve_timeline,
)


def test_fy_split_at_april():
    assert fy_for_date(date(2024, 3, 31)) == (2023, 24)
    assert fy_for_date(date(2024, 4, 1)) == (2024, 25)
    assert fy_for_date(date(2024, 12, 31)) == (2024, 25)


def test_fy_label():
    assert fy_label_for_date(date(2024, 12, 15)) == "FY 2024-25"
    assert fy_label_for_date(date(2026, 5, 20)) == "FY 2026-27"
    assert fy_label_for_date(date(2026, 3, 31)) == "FY 2025-26"


def test_fy_bounds():
    s, e = fy_bounds(date(2024, 12, 15))
    assert s == date(2024, 4, 1)
    assert e == date(2025, 3, 31)


def test_month_bounds():
    s, e = month_bounds(date(2024, 12, 15))
    assert s == date(2024, 12, 1)
    assert e == date(2024, 12, 31)
    s, e = month_bounds(date(2024, 2, 10))
    assert s == date(2024, 2, 1)
    assert e == date(2024, 2, 29)  # 2024 is leap


def test_previous_month():
    s, e = previous_month_bounds(date(2024, 3, 5))
    assert s == date(2024, 2, 1)
    assert e == date(2024, 2, 29)
    s, e = previous_month_bounds(date(2024, 1, 5))
    assert s == date(2023, 12, 1)
    assert e == date(2023, 12, 31)


def test_resolve_ytd():
    p = resolve_timeline("YTD", anchor=date(2024, 12, 30),
                         data_min=date(2024, 12, 1), data_max=date(2024, 12, 30))
    assert p.start == date(2024, 12, 1)  # FY started Apr 1 but data min is Dec 1
    assert p.end == date(2024, 12, 30)
    assert p.fy_label == "FY 2024-25"


def test_resolve_dec_picks_most_recent_year_with_data():
    p = resolve_timeline("Dec", anchor=date(2024, 12, 30),
                         data_min=date(2024, 12, 5), data_max=date(2024, 12, 30))
    assert p.start == date(2024, 12, 5)
    assert p.end == date(2024, 12, 30)


def test_pct_change():
    assert pct_change(100, 80) == 25.0
    assert pct_change(80, 100) == -20.0
    assert pct_change(100, 0) is None
