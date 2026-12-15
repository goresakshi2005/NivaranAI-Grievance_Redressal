"""Incident bookkeeping (spec 8.5, 8.6). An incident only groups tickets: it never closes, merges or hides one."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Category, Incident, IncidentLink, Ticket
from app.services.audit import write_audit
from app.services.priority import priority, raise_label

FINISHED = ("CLOSED", "REJECTED")


def display_id(incident_id: uuid.UUID | str) -> str:
    return f"INC-{str(incident_id).replace('-', '')[:8]}"


def apply_priority(db: Session, ticket: Ticket) -> tuple[float, str]:
    """Score and label from the formula. A label an officer chose is kept."""
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    incident = db.get(Incident, ticket.incident_id) if ticket.incident_id else None
    score, label = priority(
        category.default_priority if category else None, ticket.urgency, ticket.draft["affected_scope"],
        incident.ticket_count if incident else 0,
    )
    ticket.priority_score = score
    overridden = db.scalar(select(AuditLog.audit_id).where(
        AuditLog.ticket_id == ticket.ticket_id, AuditLog.step == "officer:set_priority").limit(1))
    if not overridden:
        ticket.priority_label = raise_label(label, ticket.dispute_count)
    return score, ticket.priority_label


def refresh_incident(db: Session, incident_id: uuid.UUID, *, reprioritise: bool = False) -> Incident:
    """Recounts from the links. An incident is RESOLVED when none of its tickets is open."""
    incident = db.get(Incident, incident_id)
    members = db.scalars(select(Ticket).join(IncidentLink, IncidentLink.ticket_id == Ticket.ticket_id)
                         .where(IncidentLink.incident_id == incident_id)).all()
    incident.ticket_count = len(members)
    incident.status = "OPEN" if any(t.status not in FINISHED for t in members) else "RESOLVED"
    if reprioritise:
        db.flush()
        for ticket in members:
            if ticket.status not in FINISHED:
                apply_priority(db, ticket)
    return incident


def link(db: Session, incident: Incident, ticket: Ticket, similarity: float | None) -> None:
    db.add(IncidentLink(incident_id=incident.incident_id, ticket_id=ticket.ticket_id, similarity=similarity, linked_by="AI_SYSTEM"))
    ticket.incident_id = incident.incident_id
    incident.last_seen_at = max(incident.last_seen_at, ticket.created_at)
    write_audit(
        db, actor_type="AI_SYSTEM", actor_id="dedup", step="tool:link_incident", action="link_incident",
        ticket_id=ticket.ticket_id, affected_record=f"tickets/{ticket.ticket_id}",
        output={"incident": display_id(incident.incident_id), "similarity": similarity},
        reason=f"Grouped into incident {display_id(incident.incident_id)}. The ticket keeps its own number and status.",
    )
    db.flush()


def unlink(db: Session, ticket: Ticket) -> Incident:
    incident_id = ticket.incident_id
    db.delete(db.get(IncidentLink, (incident_id, ticket.ticket_id)))
    ticket.incident_id = None
    db.flush()
    apply_priority(db, ticket)
    return refresh_incident(db, incident_id, reprioritise=True)


def lock_category(db: Session, category_id: str) -> None:
    """Two reports of one problem can arrive together; this makes the second see the first one's incident."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"dedup:{category_id}"))))
