"""Confirmation reminders (docs/DECISIONS.md #111). A resolution the citizen has not answered gets one reminder
after CONFIRM_REMINDER_DAYS. After twice that an officer may close it. The scheduler itself never closes anything."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Ticket
from app.db.session import SessionLocal
from app.services.audit import write_audit
from app.services.notifications import add_notifications

WAITING = "RESOLVED_PENDING_CONFIRMATION"


def days_waiting(ticket: Ticket, now: dt.datetime) -> float | None:
    """Days since the resolution was proposed, or None when the ticket is not waiting for the citizen."""
    if ticket.status != WAITING or ticket.resolved_at is None:
        return None
    return (now - ticket.resolved_at).total_seconds() / 86400


def can_close_unconfirmed(ticket: Ticket, now: dt.datetime) -> bool:
    """True once the citizen was reminded and twice the reminder time has passed with no answer."""
    waited = days_waiting(ticket, now)
    return waited is not None and ticket.confirm_reminded_at is not None and waited >= 2 * settings.CONFIRM_REMINDER_DAYS


def awaiting_confirmation(db: Session, now: dt.datetime) -> list[Ticket]:
    """Tickets an officer may now close, longest wait first."""
    rows = db.scalars(select(Ticket).where(Ticket.status == WAITING).order_by(Ticket.resolved_at))
    return [t for t in rows if can_close_unconfirmed(t, now)]


def send_reminders(now: dt.datetime | None = None) -> list[str]:
    """One reminder per proposed resolution. The row lock makes two runs at once send it only once."""
    now = now or dt.datetime.now(dt.UTC)
    before = now - dt.timedelta(days=settings.CONFIRM_REMINDER_DAYS)
    with SessionLocal() as db:
        due = db.scalars(
            select(Ticket).where(Ticket.status == WAITING, Ticket.resolved_at <= before, Ticket.confirm_reminded_at.is_(None))
            .order_by(Ticket.ticket_id).with_for_update(skip_locked=True)
        ).all()
        for ticket in due:
            channels = add_notifications(db, ticket, "CONFIRM_REMINDER")
            ticket.confirm_reminded_at = now
            write_audit(
                db, actor_type="SCHEDULER", actor_id="reminders", step="sla", action="confirm_reminder",
                ticket_id=ticket.ticket_id, affected_record=f"tickets/{ticket.ticket_id}",
                output={"template_id": "CONFIRM_REMINDER", "channels": channels, "days_waiting": round(days_waiting(ticket, now), 1)},
                reason=f"No answer {settings.CONFIRM_REMINDER_DAYS} days after the resolution was proposed, so the citizen was reminded once.",
            )
        db.commit()
        return [t.ticket_id for t in due]
