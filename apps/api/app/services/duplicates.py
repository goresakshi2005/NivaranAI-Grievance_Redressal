"""Duplicate candidates (spec 8.6): same problem, same place, same days. Used by the dedup node and, before a
ticket exists, by the citizen's "similar complaints near you" note."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, CategoryStats, Ticket
from app.services.incidents import FINISHED
from app.services.places import same_locality

NO_LOCATION_THRESHOLD = 0.92  # spec 8.6: stricter when the new complaint has no taluka


@dataclass(frozen=True)
class Candidate:
    ticket: Ticket
    similarity: float
    threshold: float

    @property
    def matches(self) -> bool:
        return self.similarity >= self.threshold


def threshold_for(taluka: str | None, locality: str | None, other_taluka: str | None, other_locality: str | None) -> float | None:
    """The similarity needed to call two complaints the same problem, or None if the places rule it out."""
    if taluka and other_taluka and taluka != other_taluka:
        return None
    same_taluka = bool(taluka and other_taluka)
    if same_locality(locality, other_locality, same_taluka=same_taluka):
        return settings.DEDUP_SIMILARITY_SAME_LOCALITY
    if same_taluka:
        return settings.DEDUP_SIMILARITY_SAME_TALUKA
    return NO_LOCATION_THRESHOLD if not taluka else None


def window_for(db: Session, category_id: str | None) -> dt.timedelta:
    """How far apart two reports of one problem may be. A kind of problem that usually takes long to fix stays the
    same problem for longer, so the window is that category's median time to resolve in the history, within limits."""
    median = db.scalar(select(CategoryStats.median_days).where(CategoryStats.category_id == category_id)) if category_id else None
    if median is None:
        return dt.timedelta(hours=settings.DEDUP_WINDOW_HOURS)
    return dt.timedelta(hours=min(max(float(median) * 24, settings.DEDUP_WINDOW_MIN_HOURS), settings.DEDUP_WINDOW_MAX_HOURS))


def find_candidates(
    db: Session, vector: list[float], *, taluka: str | None, locality: str | None, at: dt.datetime,
    category_id: str | None = None, exclude: str | None = None, public_only: bool = False, closed: bool = False,
) -> list[Candidate]:
    """Best first. `public_only` leaves out every ticket that is, or might be, sensitive. `closed` looks instead at
    tickets closed in the last RECURRENCE_WINDOW_DAYS: a match there means the fix did not hold."""
    stmt = select(Ticket, Ticket.embedding.cosine_distance(vector)).where(Ticket.embedding.is_not(None))
    if closed:
        stmt = stmt.where(Ticket.status == "CLOSED", Ticket.closed_at >= at - dt.timedelta(days=settings.RECURRENCE_WINDOW_DAYS))
    else:
        window = window_for(db, category_id)
        stmt = stmt.where(Ticket.status.not_in(FINISHED), Ticket.created_at.between(at - window, at + window))
    if category_id:
        stmt = stmt.where(Ticket.category_id == category_id)
    if exclude:
        stmt = stmt.where(Ticket.ticket_id != exclude)
    if public_only:
        stmt = stmt.join(Category, Category.category_id == Ticket.category_id).where(
            Category.sensitive.is_(False), Category.identity_hiding.is_(False), Ticket.identity_protected.is_(False)
        )
    # Sorted here, not in SQL: an approximate index scan could drop rows once the filters are applied.
    found = []
    for ticket, distance in db.execute(stmt):
        threshold = threshold_for(taluka, locality, ticket.taluka, ticket.locality)
        if threshold is not None:
            found.append(Candidate(ticket, round(1 - float(distance), 4), threshold))
    return sorted(found, key=lambda c: (-c.similarity, c.ticket.ticket_id))
