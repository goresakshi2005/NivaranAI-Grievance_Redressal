"""Counting helpers shared by the analytics and public pages (docs/DECISIONS.md #115, #116)."""
from __future__ import annotations

import datetime as dt
import statistics
from collections.abc import Iterable

from app.config import settings
from app.db.models import Category, Ticket
from app.services.incidents import FINISHED

PROTECTED = "Protected categories"  # sensitive and identity-hiding kinds, never broken down further
UNCLASSIFIED = "Not classified"


def cell(n: int) -> int | None:
    """A public count. Below SMALL_CELL_MIN it is withheld, so no small group can be picked out. Zero says nothing
    about anyone and is shown."""
    return n if n == 0 or n >= settings.SMALL_CELL_MIN else None


def share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def public_share(part: int, whole: int) -> float | None:
    """A share is shown only when the group and both of its parts are large enough or empty."""
    if whole < settings.SMALL_CELL_MIN or cell(part) is None or cell(whole - part) is None:
        return None
    return share(part, whole)


def is_protected(category: Category | None) -> bool:
    return bool(category and (category.sensitive or category.identity_hiding))


def local_day(ts: dt.datetime) -> dt.date:
    return (ts + dt.timedelta(minutes=settings.REPORT_UTC_OFFSET_MINUTES)).date()


def is_open(ticket: Ticket) -> bool:
    return ticket.status not in FINISHED


def median_days(spans: Iterable[dt.timedelta]) -> float | None:
    days = [s.total_seconds() / 86400 for s in spans]
    return round(statistics.median(days), 2) if days else None


def rates(tickets: list[Ticket]) -> dict:
    """The headline figures, defined once so the officer page and the public page cannot disagree."""
    closed = [t for t in tickets if t.status == "CLOSED" and t.closed_at]
    judged = [t for t in tickets if t.resolved_at and t.due_at]
    reached_fix = [t for t in tickets if t.resolved_at or t.dispute_count or t.status == "CLOSED"]
    return {
        "median_resolve_days": median_days(t.closed_at - t.created_at for t in closed), "closed_n": len(closed),
        "sla_on_time": sum(t.resolved_at <= t.due_at for t in judged), "sla_n": len(judged),
        "auto_lane": sum(t.route == "auto" for t in tickets), "decided_n": len(tickets),
        "reopened": sum(t.dispute_count > 0 for t in reached_fix), "reached_fix_n": len(reached_fix),
    }
