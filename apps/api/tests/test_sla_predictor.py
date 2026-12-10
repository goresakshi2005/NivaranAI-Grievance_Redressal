"""category_stats computation from a small fixture history (spec 8.7, 17.1). No DB, no model needed.
M7 extends this file with risk-score bands, escalation idempotency, level 2 and recurrence counts."""
from __future__ import annotations

import datetime as dt

import pytest

from app.services.sla_predictor import HistRow, global_stats, percentile, stats_from_rows

D0 = dt.date(2026, 1, 1)


def row(cat: str, duration: int | None, sla: int = 5, auto: bool = False) -> HistRow:
    res = None if duration is None else D0 + dt.timedelta(days=duration)
    return HistRow(cat, D0, res, sla, auto)


def test_percentile_linear_interpolation():
    assert percentile([1, 2, 3, 4, 5], 50) == 3.0
    assert percentile([1, 2, 3, 4, 5], 80) == pytest.approx(4.2)   # numpy convention
    assert percentile([7], 80) == 7.0
    with pytest.raises(ValueError):
        percentile([], 50)


def test_stats_from_rows_basic():
    rows = [row("C001", 2), row("C001", 4), row("C001", 6), row("C001", 8), row("C001", None)]
    s = stats_from_rows(rows)["C001"]
    assert s["n_resolved"] == 4
    assert s["median_days"] == 5.0
    assert s["p80_days"] == pytest.approx(6.8)
    assert s["breach_rate"] == pytest.approx(2 / 4)       # 6 and 8 exceed sla 5
    assert s["auto_close_rate"] == 0.0


def test_breach_is_strictly_greater_than_sla():
    s = stats_from_rows([row("C005", 2, sla=2), row("C005", 3, sla=2)])["C005"]
    assert s["breach_rate"] == pytest.approx(0.5)


def test_auto_close_rate_uses_all_rows_of_category():
    rows = [row("C006", 1, auto=True), row("C006", 1), row("C006", None), row("C006", None)]
    assert stats_from_rows(rows)["C006"]["auto_close_rate"] == pytest.approx(0.25)


def test_category_without_resolved_rows_is_omitted():
    assert "C014" not in stats_from_rows([row("C014", None), row("C014", None)])
    assert stats_from_rows([]) == {}


def test_global_stats_merges_categories():
    g = global_stats([row("C001", 2), row("C002", 4), row("C003", None, sla=1)])
    assert g is not None and g["n_resolved"] == 2 and g["median_days"] == 3.0
