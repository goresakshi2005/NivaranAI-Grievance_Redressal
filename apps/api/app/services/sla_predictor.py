"""SLA statistics and prediction (spec 8.7). M1: category_stats computed from history rows that have a
resolution_date. M7 adds the scheduled risk scoring and escalation."""
from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from typing import Iterable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Category, CategoryStats, History

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class HistRow:
    category_id: str
    submission_date: dt.date
    resolution_date: dt.date | None
    sla_days: int | None
    ai_auto_closed: bool


def percentile(sorted_values: list[float], p: float) -> float:
    """Linear-interpolated percentile (same convention as numpy's default), p in 0..100."""
    if not sorted_values:
        raise ValueError("no values")
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    k = (len(sorted_values) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(sorted_values) - 1)
    frac = k - lo
    return float(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac)


def stats_from_rows(rows: Iterable[HistRow]) -> dict[str, dict[str, float]]:
    """Per-category: n_resolved, median_days, p80_days, breach_rate (duration > sla_days, over resolved
    rows), auto_close_rate (ai_auto_closed over all rows of the category). Categories with no resolved
    rows are omitted (the predictor falls back to global stats for them, spec 8.7)."""
    by_cat: dict[str, dict[str, list]] = {}
    for r in rows:
        b = by_cat.setdefault(r.category_id, {"durations": [], "breaches": [], "auto": []})
        b["auto"].append(1 if r.ai_auto_closed else 0)
        if r.resolution_date is not None:
            d = (r.resolution_date - r.submission_date).days
            b["durations"].append(d)
            b["breaches"].append(1 if (r.sla_days is not None and d > r.sla_days) else 0)
    out: dict[str, dict[str, float]] = {}
    for cat, b in by_cat.items():
        if not b["durations"]:
            continue
        durs = sorted(b["durations"])
        out[cat] = {
            "n_resolved": len(durs),
            "median_days": percentile(durs, 50),
            "p80_days": percentile(durs, 80),
            "breach_rate": sum(b["breaches"]) / len(durs),
            "auto_close_rate": sum(b["auto"]) / len(b["auto"]),
        }
    return out


def global_stats(rows: Iterable[HistRow]) -> dict[str, float] | None:
    """Fallback used by the predictor when a category has no stats row."""
    merged = [HistRow("ALL", r.submission_date, r.resolution_date, r.sla_days, r.ai_auto_closed) for r in rows]
    return stats_from_rows(merged).get("ALL")


def compute_category_stats(db: Session) -> int:
    """Recompute the category_stats table from `history`. Idempotent. Returns the row count."""
    rows = [
        HistRow(h.category_id, h.submission_date, h.resolution_date, h.sla_days, bool(h.ai_auto_closed))
        for h in db.scalars(select(History)).all()
    ]
    stats = stats_from_rows(rows)
    known = set(db.scalars(select(Category.category_id)).all())
    db.execute(delete(CategoryStats))
    n = 0
    for cat, s in stats.items():
        if cat not in known:
            continue
        db.add(CategoryStats(category_id=cat, **s))
        n += 1
    db.commit()
    log.info("category_stats computed for %d categories", n)
    return n
