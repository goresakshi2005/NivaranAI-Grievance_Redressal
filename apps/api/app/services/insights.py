"""Observations for officers, made by counting (docs/DECISIONS.md #117, #118). Nothing here changes a ticket.

Surge: more complaints of one kind in one taluka than the demo history makes likely. Quiet area: a locality that
files far fewer complaints than its own past share. Both are prompts to look, not findings."""
from __future__ import annotations

import datetime as dt
import logging
import math
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, History, Insight, Ticket
from app.db.session import SessionLocal
from app.services.audit import write_audit
from app.services.places import same_locality

log = logging.getLogger(__name__)


def poisson_tail(k: int, mean: float) -> float:
    """P(X >= k) for a Poisson count with this mean."""
    if k <= 0:
        return 1.0
    if mean <= 0:
        return 0.0
    below = sum(math.exp(-mean + i * math.log(mean) - math.lgamma(i + 1)) for i in range(k))
    return max(0.0, 1.0 - below)


def binomial_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for n tries with chance p each."""
    if k >= n:
        return 1.0
    return min(1.0, sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1)))


def _history_days(db: Session) -> int:
    first, last = db.execute(select(func.min(History.submission_date), func.max(History.submission_date))).one()
    return (last - first).days + 1 if first else 0


def find_surges(db: Session, now: dt.datetime) -> list[dict]:
    """Category and taluka pairs with at least SURGE_MIN_COUNT complaints in the window, where the history's own
    rate makes that many unlikely. Sensitive categories are left out: they are never shown by place."""
    since = now - dt.timedelta(hours=settings.SURGE_WINDOW_HOURS)
    open_kinds = {c.category_id: c for c in db.scalars(select(Category)) if not (c.sensitive or c.identity_hiding)}
    recent = db.execute(
        select(Ticket.category_id, Ticket.taluka, func.count()).where(Ticket.created_at >= since, Ticket.taluka.is_not(None))
        .group_by(Ticket.category_id, Ticket.taluka).having(func.count() >= settings.SURGE_MIN_COUNT)
    ).all()
    days = _history_days(db)
    found = []
    for category_id, taluka, count in recent:
        if category_id not in open_kinds:
            continue
        past = db.scalar(select(func.count()).select_from(History).where(
            History.category_id == category_id, func.lower(History.broad_location_taluka) == taluka.lower()))
        expected = past / days * settings.SURGE_WINDOW_HOURS / 24 if days else 0.0
        p = poisson_tail(count, expected)
        if p < settings.SURGE_P_VALUE:
            found.append({"category_id": category_id, "category": open_kinds[category_id].subcategory, "taluka": taluka,
                          "count": count, "expected": round(expected, 2), "p_value": p})
    return sorted(found, key=lambda s: (s["p_value"], -s["count"]))


def find_quiet_areas(db: Session, now: dt.datetime) -> list[dict]:
    """Localities whose complaints in the period are far below their share of the history. Counts only, of all
    kinds together, so nothing is said about any category in a place."""
    since = now - dt.timedelta(days=settings.QUIET_PERIOD_DAYS)
    past = Counter(db.execute(select(History.broad_location_taluka, History.broad_location_locality)).all())
    total_past = sum(past.values())
    current = db.execute(select(Ticket.taluka, Ticket.locality).where(Ticket.created_at >= since, Ticket.taluka.is_not(None))).all()
    n = len(current)
    if not n or not total_past:
        return []
    found = []
    for (taluka, locality), seen_before in past.items():
        share = seen_before / total_past
        expected = share * n
        if expected < settings.QUIET_MIN_EXPECTED:
            continue  # too few complaints overall to say anything about one place
        seen_now = sum(1 for t, loc in current if t.lower() == taluka.lower() and same_locality(loc, locality, same_taluka=True))
        p = binomial_cdf(seen_now, n, share)
        if p < settings.QUIET_P_VALUE:
            found.append({"taluka": taluka, "locality": locality, "count": seen_now, "expected": round(expected, 1), "p_value": p})
    return sorted(found, key=lambda q: q["p_value"])


def _already_noted(db: Session, kind: str, scope: dict, since: dt.datetime) -> bool:
    """Dismissed ones count too: a dismissed warning must not come back an hour later."""
    return db.scalar(select(Insight.id).where(Insight.kind == kind, Insight.created_at >= since, Insight.scope.contains(scope)).limit(1)) is not None


def run_insights(now: dt.datetime | None = None) -> dict:
    """Stores what is new. Run hourly by the scheduler, and by an officer on demand."""
    now = now or dt.datetime.now(dt.UTC)
    added = {"surges": 0, "quiet_areas": 0}
    with SessionLocal() as db:
        for s in find_surges(db, now):
            scope = {"category_id": s["category_id"], "taluka": s["taluka"]}
            if _already_noted(db, "surge", scope, now - dt.timedelta(hours=settings.SURGE_WINDOW_HOURS)):
                continue
            db.add(Insight(
                kind="surge", scope=scope | {"count": s["count"], "expected": s["expected"]}, score=s["count"], made_by="SCHEDULER",
                title=f"Unusual rise: {s['category']} in {s['taluka']}",
                body=(f"{s['count']} complaints in the last {settings.SURGE_WINDOW_HOURS} hours. The demo history suggests "
                      f"about {s['expected']:g} in that time. Worth a look before more arrive."),
            ))
            write_audit(db, actor_type="SCHEDULER", actor_id="insights", step="insights", action="surge_detected",
                        output={**scope, "count": s["count"], "expected": s["expected"]},
                        reason=f"{s['count']} complaints of one kind in one taluka, against about {s['expected']:g} expected.")
            added["surges"] += 1
        for q in find_quiet_areas(db, now):
            scope = {"taluka": q["taluka"], "locality": q["locality"]}
            if _already_noted(db, "quiet_area", scope, now - dt.timedelta(days=settings.QUIET_PERIOD_DAYS)):
                continue
            db.add(Insight(
                kind="quiet_area", scope=scope | {"count": q["count"], "expected": q["expected"]}, score=q["expected"] - q["count"],
                made_by="SCHEDULER", title=f"Quieter than its own past: {q['locality']}, {q['taluka']}",
                body=(f"{q['count']} complaints in the last {settings.QUIET_PERIOD_DAYS} days. Its share of past complaints suggests "
                      f"about {q['expected']:g}. A prompt to check that people there can reach the service, not proof of under-reporting."),
            ))
            added["quiet_areas"] += 1
        db.commit()
    if any(added.values()):
        log.info("insights run: %s", added)
    return added


def scheduled_insights() -> None:
    try:
        run_insights()
    except Exception as exc:  # noqa: BLE001 - try again at the next interval
        log.error("insights run failed: %s", type(exc).__name__)
