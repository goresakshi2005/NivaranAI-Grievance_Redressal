"""SLA statistics, risk scoring and escalation (spec 8.7). Statistics come from history rows that have a
resolution_date; they are demo data, so every result is labelled an estimate."""
from __future__ import annotations

import datetime as dt
import logging
import uuid
from dataclasses import dataclass
from typing import Iterable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, CategoryStats, Escalation, History, Ticket
from app.db.session import SessionLocal
from app.observability import flush, label_trace, observe, trace
from app.services.audit import write_audit
from app.services.reminders import send_reminders
from app.services.identity import mask_pii
from app.services.places import same_locality
from app.tools.registry import ESCALATABLE, Actor, raise_escalation

log = logging.getLogger(__name__)

COORDINATION_CATEGORY = "C029"  # spec 3.1: "Repeated unresolved civic issue", what a hotspot becomes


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


# --- risk (spec 8.7) ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Risk:
    score: float
    label: str
    elapsed: float  # share of the SLA that has passed
    overdue: bool
    load: float = 1.0  # the department's open tickets against the average department's

    @property
    def should_escalate(self) -> bool:
        """High risk alone is not enough: in the demo history most categories overran their SLA, so most tickets
        would escalate within a minute of filing (docs/DECISIONS.md #63)."""
        return self.label == "HIGH" and self.elapsed >= settings.SLA_ESCALATE_MIN_ELAPSED


def risk_label(score: float) -> str:
    return "HIGH" if score >= settings.SLA_RISK_ESCALATE_AT else "MEDIUM" if score >= 0.5 else "LOW"


def assess(created_at: dt.datetime, sla_days: int, p80_days: float, breach_rate: float, now: dt.datetime, load: float = 1.0) -> Risk:
    """`load` above 1 means the department holds more open tickets than the average department does right now. That
    adds up to SLA_BACKLOG_WEIGHT; a department at or below the average changes nothing (docs/DECISIONS.md #105)."""
    age = (now - created_at).total_seconds() / 86400
    elapsed = age / sla_days
    expected = max(p80_days, age)
    backlog = settings.SLA_BACKLOG_WEIGHT * min(1.0, max(0.0, load - 1.0))
    score = min(1.0, max(0.0, 0.5 * elapsed + 0.35 * expected / sla_days + 0.15 * breach_rate + backlog))
    score = round(score, 4)
    return Risk(score, risk_label(score), round(elapsed, 4), age > sla_days, round(load, 2))


def department_load(tickets: Iterable[Ticket]) -> dict[str | None, float]:
    """Each department's open tickets divided by the average over departments that have any."""
    counts: dict[str | None, int] = {}
    for t in tickets:
        counts[t.department_id] = counts.get(t.department_id, 0) + 1
    mean = sum(counts.values()) / len(counts) if counts else 1.0
    return {d: n / mean for d, n in counts.items()}


def _statistics(db: Session) -> tuple[dict[str, tuple[float, float]], tuple[float, float]]:
    """(p80_days, breach_rate) per category, and the overall values for categories without history."""
    per_category = {s.category_id: (float(s.p80_days), float(s.breach_rate)) for s in db.scalars(select(CategoryStats))}
    overall = global_stats(
        HistRow(h.category_id, h.submission_date, h.resolution_date, h.sla_days, bool(h.ai_auto_closed))
        for h in db.execute(select(
            History.category_id, History.submission_date, History.resolution_date, History.sla_days, History.ai_auto_closed
        ))
    )
    return per_category, (overall["p80_days"], overall["breach_rate"]) if overall else (0.0, 0.0)


def assess_open_tickets(db: Session, now: dt.datetime) -> list[tuple[Ticket, Risk]]:
    per_category, overall = _statistics(db)
    tickets = db.scalars(select(Ticket).where(Ticket.status.in_(ESCALATABLE), Ticket.sla_days > 0).order_by(Ticket.created_at)).all()
    load = department_load(tickets)
    return [(t, assess(t.created_at, t.sla_days, *per_category.get(t.category_id, overall), now, load[t.department_id])) for t in tickets]


# --- recurrence -----------------------------------------------------------------------------------------------

@dataclass
class Hotspot:
    category_id: str
    taluka: str | None
    locality: str
    tickets: list[Ticket]  # oldest first

    @property
    def newest(self) -> Ticket:
        return self.tickets[-1]


def find_hotspots(db: Session, now: dt.datetime) -> list[Hotspot]:
    """Places where the same kind of problem keeps coming back. Coordination cases are not counted: they are about
    the hotspot itself."""
    since = now - dt.timedelta(days=settings.RECURRENCE_WINDOW_DAYS)
    rows = db.scalars(select(Ticket).where(
        Ticket.created_at >= since, Ticket.category_id.is_not(None), Ticket.locality.is_not(None),
        Ticket.status != "REJECTED", Ticket.category_id != COORDINATION_CATEGORY,
    ).order_by(Ticket.created_at, Ticket.ticket_id))
    spots: list[Hotspot] = []
    for t in rows:
        spot = next((s for s in spots if s.category_id == t.category_id and (not s.taluka or not t.taluka or s.taluka == t.taluka)
                     and same_locality(s.locality, t.locality, same_taluka=bool(s.taluka and s.taluka == t.taluka))), None)
        if spot is None:
            spots.append(Hotspot(t.category_id, t.taluka, t.locality, [t]))
        else:
            spot.tickets.append(t)
            spot.taluka = spot.taluka or t.taluka
    found = [s for s in spots if len(s.tickets) >= settings.RECURRENCE_MIN_COUNT]
    return sorted(found, key=lambda s: -len(s.tickets))


def _record_hotspots(db: Session, now: dt.datetime) -> int:
    """One `recurrence` row per hotspot and day, on its newest ticket. It is information, so no level is raised."""
    today = now.astimezone(dt.UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    added = 0
    for spot in find_hotspots(db, now):
        ids = [t.ticket_id for t in spot.tickets]
        if db.scalar(select(Escalation.id).where(
            Escalation.kind == "recurrence", Escalation.ts >= today, Escalation.ticket_id.in_(ids)).limit(1)):
            continue
        reason = mask_pii(f"{len(ids)} similar complaints in {spot.locality} in the last {settings.RECURRENCE_WINDOW_DAYS} days.")
        newest = spot.newest.ticket_id
        db.add(Escalation(ticket_id=newest, kind="recurrence", reason=reason, level=spot.newest.escalation_level))
        write_audit(
            db, actor_type="SCHEDULER", actor_id="sla_predictor", step="sla", action="recurrence_found", ticket_id=newest,
            affected_record=f"tickets/{newest}", output={"tickets": ids}, reason=reason,
        )
        added += 1
    return added


# --- the job ---------------------------------------------------------------------------------------------------

def run_predictor(now: dt.datetime | None = None) -> dict:
    """Scores every open ticket and escalates those about to run late. Safe to run twice at once: each escalation
    re-checks the level under a row lock."""
    now = now or dt.datetime.now(dt.UTC)
    with SessionLocal() as db:
        assessed = assess_open_tickets(db, now)
        due: list[tuple[str, Risk, int]] = []
        for ticket, risk in assessed:
            ticket.sla_risk_score = risk.score
            if ticket.escalation_level == 0 and risk.should_escalate or ticket.escalation_level == 1 and risk.overdue:
                due.append((ticket.ticket_id, risk, ticket.escalation_level))
        hotspots = _record_hotspots(db, now)
        scores = [(t.ticket_id, r) for t, r in assessed]
        db.commit()
    escalated = _escalate(due, scores) if due else []
    if escalated or hotspots:
        log.info("sla run: %d tickets, escalated %s, %d new hotspots", len(scores), escalated, hotspots)
    reminded = send_reminders(now)
    if reminded:
        log.info("sla run: reminded %s to confirm", reminded)
    return {"evaluated": len(scores), "escalated": escalated, "new_hotspots": hotspots, "reminded": reminded}


def _escalate(due: list[tuple[str, Risk, int]], scores: list[tuple[str, Risk]]) -> list[str]:
    """Runs that change nothing are not traced: at one run a minute they would bury the useful ones."""
    actor = Actor("SCHEDULER", "sla_predictor")
    done = []
    with trace(str(uuid.uuid4()), "sla-run", trace_name="sla-run", input={"open_tickets": len(scores)}) as root:
        for ticket_id, risk in scores:
            with observe(f"assess:{ticket_id}", "evaluator") as span:
                span.update(output={"risk_score": risk.score, "risk_label": risk.label, "sla_used": risk.elapsed, "overdue": risk.overdue})
        for ticket_id, risk, level in due:
            used = f"{risk.elapsed:.0%} of the allowed time has passed"
            reason = (f"The deadline has passed ({used})." if level else
                      f"Likely to miss its deadline: {used}, estimated risk {risk.score:.2f} (from demo history).")
            try:
                result = raise_escalation(ticket_id, "sla_risk", risk.score, reason, actor, from_level=level, rule_id="SLA_RISK_HIGH")
                if not result.get("skipped"):
                    done.append(ticket_id)
            except Exception as exc:  # noqa: BLE001 - one ticket must not stop the others
                log.warning("escalation of %s failed: %s", ticket_id, type(exc).__name__)
        root.update(output={"escalated": done})
        label_trace(tags=["job:sla"], metadata={"escalated": len(done)})
    flush()
    return done


def scheduled_run() -> None:
    try:
        run_predictor()
    except Exception as exc:  # noqa: BLE001 - try again at the next interval
        log.error("sla run failed: %s", type(exc).__name__)
