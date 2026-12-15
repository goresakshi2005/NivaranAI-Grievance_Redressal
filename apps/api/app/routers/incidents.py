"""Incident groups for officers (spec 11.5)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Incident, IncidentLink, Ticket
from app.db.session import get_db
from app.routers.review import require_officer
from app.services.incidents import display_id

router = APIRouter(prefix="/api/incidents", tags=["incidents"], dependencies=[Depends(require_officer)])


@router.get("")
def list_incidents(status: Literal["OPEN", "RESOLVED"] | None = None, db: Session = Depends(get_db)) -> list[dict]:
    """Largest first. Every ticket is listed with its own status."""
    stmt = select(Incident, Category).join(Category, Category.category_id == Incident.category_id).where(Incident.ticket_count > 0)
    if status:
        stmt = stmt.where(Incident.status == status)
    stmt = stmt.order_by(Incident.ticket_count.desc(), Incident.last_seen_at.desc())
    members: dict = {}
    for link, ticket in db.execute(
        select(IncidentLink, Ticket).join(Ticket, Ticket.ticket_id == IncidentLink.ticket_id).order_by(Ticket.created_at)
    ):
        members.setdefault(link.incident_id, []).append({
            "ticket_id": ticket.ticket_id, "status": ticket.status, "priority_label": ticket.priority_label,
            "similarity": float(link.similarity) if link.similarity is not None else None,
            "summary": ticket.description_redacted, "created_at": ticket.created_at.isoformat(),
        })
    return [
        {
            **incident.as_dict(), "display_id": display_id(incident.incident_id), "category": category.subcategory,
            "sensitive": category.sensitive, "tickets": members.get(incident.incident_id, []),
        }
        for incident, category in db.execute(stmt)
    ]
