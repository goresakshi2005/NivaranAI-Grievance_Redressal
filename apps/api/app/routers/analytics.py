"""Analytics, the hotspot heat grid and the overview for officers (docs/DECISIONS.md #115). Read-only counts.
Sensitive and identity-hiding categories appear in totals and by department, never by category or place."""
from __future__ import annotations

import datetime as dt
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Department, History, Ticket
from app.db.session import get_db
from app.routers.insights import open_insights
from app.routers.review import require_officer
from app.services.aggregates import PROTECTED, UNCLASSIFIED, is_open, is_protected, local_day, median_days, rates, share
from app.services.incidents import display_id
from app.services.reminders import awaiting_confirmation
from app.services.sla_predictor import assess_open_tickets

router = APIRouter(prefix="/api/analytics", tags=["analytics"], dependencies=[Depends(require_officer)])

WAITING_FOR_OFFICER = ("SUBMITTED", "UNDER_REVIEW", "REOPENED")


@router.get("")
def summary(
    days: int = Query(30, ge=1, le=365), department_id: str | None = None, db: Session = Depends(get_db)
) -> dict:
    now = dt.datetime.now(dt.UTC)
    since = now - dt.timedelta(days=days)
    query = select(Ticket).where(Ticket.created_at >= since)
    if department_id:
        query = query.where(Ticket.department_id == department_id)
    tickets = db.scalars(query).all()
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    departments = {d.department_id: d.department_name for d in db.scalars(select(Department))}

    first = local_day(since)
    volume = {first + dt.timedelta(days=i): {"auto": 0, "human": 0} for i in range((local_day(now) - first).days + 1)}
    by_category: Counter = Counter()
    by_department: dict = defaultdict(lambda: {"received": 0, "open": 0, "overdue": 0, "ages": []})
    by_assignee: Counter = Counter()
    for t in tickets:
        volume[local_day(t.created_at)]["auto" if t.route == "auto" else "human"] += 1
        category = categories.get(t.category_id)
        by_category[None if category is None else PROTECTED if is_protected(category) else t.category_id] += 1
        d = by_department[t.department_id]
        d["received"] += 1
        if is_open(t):
            d["open"] += 1
            d["overdue"] += bool(t.due_at and t.due_at < now)
            d["ages"].append(now - t.created_at)
            if t.assignee:
                by_assignee[t.assignee] += 1

    def category_name(key: str | None) -> str:
        return UNCLASSIFIED if key is None else key if key == PROTECTED else categories[key].subcategory

    r = rates(tickets)
    return {
        "range": {"days": days, "since": since.isoformat(), "until": now.isoformat(), "department_id": department_id},
        "totals": {
            "received": len(tickets), "open": sum(is_open(t) for t in tickets),
            "closed": sum(t.status == "CLOSED" for t in tickets), "rejected": sum(t.status == "REJECTED" for t in tickets),
        },
        "rates": {
            "median_resolve_days": r["median_resolve_days"], "closed_n": r["closed_n"],
            "sla_compliance": share(r["sla_on_time"], r["sla_n"]), "sla_n": r["sla_n"],
            "ai_lane_share": share(r["auto_lane"], r["decided_n"]), "decided_n": r["decided_n"],
            "reopen_rate": share(r["reopened"], r["reached_fix_n"]), "reached_fix_n": r["reached_fix_n"],
        },
        "volume": [{"day": day.isoformat(), **counts} for day, counts in sorted(volume.items())],
        "by_category": [
            {"category_id": key if key in categories else None, "name": category_name(key), "count": n}
            for key, n in sorted(by_category.items(), key=lambda kv: (-kv[1], category_name(kv[0])))
        ],
        "by_department": sorted((
            {"department_id": key, "name": departments.get(key, "No department yet"), "received": d["received"], "open": d["open"],
             "overdue": d["overdue"], "breach_share": share(d["overdue"], d["open"]), "median_age_days": median_days(d["ages"])}
            for key, d in by_department.items()
        ), key=lambda d: (-d["received"], d["name"])),
        "by_assignee": [{"assignee": a, "open": n} for a, n in by_assignee.most_common()],
    }


@router.get("/heatgrid")
def heat_grid(db: Session = Depends(get_db)) -> dict:
    """Open complaints by taluka and category. The data has place names and no coordinates, so this is a grid, not
    a map. Protected categories are counted in `left_out` only."""
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    cells: dict = defaultdict(lambda: {"count": 0, "ticket_ids": [], "incidents": set()})
    left_out = {"protected": 0, "no_place_or_category": 0}
    known = {t.lower(): t for t in db.scalars(select(History.broad_location_taluka).distinct())}
    for t in db.scalars(select(Ticket).order_by(Ticket.created_at.desc())):
        if not is_open(t):
            continue
        category = categories.get(t.category_id)
        if category is None or not t.taluka:
            left_out["no_place_or_category"] += 1
        elif is_protected(category):
            left_out["protected"] += 1
        else:
            taluka = known.setdefault(t.taluka.lower(), t.taluka)  # one row per taluka, however it was typed
            c = cells[(taluka, t.category_id)]
            c["count"] += 1
            if len(c["ticket_ids"]) < 10:
                c["ticket_ids"].append(t.ticket_id)
            if t.incident_id:
                c["incidents"].add(display_id(t.incident_id))
    totals: Counter = Counter()
    for (_, category_id), c in cells.items():
        totals[category_id] += c["count"]
    return {
        "talukas": sorted(known.values()),
        "categories": [{"category_id": k, "name": categories[k].subcategory, "open": n} for k, n in totals.most_common()],
        "cells": [{"taluka": taluka, "category_id": category_id, "count": c["count"], "ticket_ids": c["ticket_ids"],
                   "incidents": sorted(c["incidents"])} for (taluka, category_id), c in sorted(cells.items())],
        "max": max((c["count"] for c in cells.values()), default=0),
        "left_out": left_out,
    }


@router.get("/overview")
def overview(db: Session = Depends(get_db)) -> dict:
    """The officer's first page: where things stand now."""
    now = dt.datetime.now(dt.UTC)
    names = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    assessed = assess_open_tickets(db, now)
    today = local_day(now)
    tickets = db.scalars(select(Ticket)).all()
    at_risk = sorted(assessed, key=lambda pair: (-pair[1].overdue, -pair[1].score))[:5]
    return {
        "tiles": {
            "new_today": sum(local_day(t.created_at) == today for t in tickets),
            "open": sum(is_open(t) for t in tickets),
            "waiting_for_officer": sum(t.route == "human" and t.status in WAITING_FOR_OFFICER for t in tickets),
            "high_risk": sum(r.label == "HIGH" for _, r in assessed),
            "overdue": sum(r.overdue for _, r in assessed),
            "awaiting_confirmation": len(awaiting_confirmation(db, now)),
        },
        "at_risk": [
            {"ticket_id": t.ticket_id, "department": names.get(t.department_id), "status": t.status, "risk_score": r.score,
             "risk_label": r.label, "sla_used": r.elapsed, "overdue": r.overdue, "escalation_level": t.escalation_level}
            for t, r in at_risk
        ],
        "insights": open_insights(db, limit=10),
    }
