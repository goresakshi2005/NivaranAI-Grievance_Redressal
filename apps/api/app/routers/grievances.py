"""Citizen's view of their own tickets (spec 11.3)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graph import run_dispute
from app.db.models import Citizen, Department, Dispute, Escalation, Incident, Notification, StatusHistory, Ticket
from app.db.session import get_db
from app.routers.intake import current_citizen
from app.services.audit import write_audit
from app.services.priority import raise_label
from app.services.progress import pipeline_progress
from app.services.status import set_status
from app.services.why_card import why_card
from app.tools.registry import Actor, safely_notify, update_status

router = APIRouter(prefix="/api/grievances", tags=["grievances"])


def _own_ticket(db: Session, ticket_id: str, citizen: Citizen) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.citizen_id != citizen.citizen_id:
        raise HTTPException(404, "ticket not found")  # same answer either way: do not reveal that it exists
    return ticket


def _brief(ticket: Ticket) -> dict:
    t = ticket.as_dict()
    return {
        **{k: t[k] for k in ("ticket_id", "status", "created_at", "language", "taluka", "locality")},
        "description": ticket.draft["description_original"],
    }


@router.get("")
def list_own(
    citizen_id: uuid.UUID | None = None, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)
) -> list[dict]:
    if citizen_id and citizen_id != citizen.citizen_id:
        raise HTTPException(403, "you can only list your own complaints")
    rows = db.scalars(select(Ticket).where(Ticket.citizen_id == citizen.citizen_id).order_by(Ticket.created_at.desc()))
    return [_brief(t) for t in rows]


@router.get("/{ticket_id}")
def get_own(ticket_id: str, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    ticket = _own_ticket(db, ticket_id, citizen)
    history = db.scalars(select(StatusHistory).where(StatusHistory.ticket_id == ticket_id).order_by(StatusHistory.id)).all()
    sent = db.scalars(select(Notification).where(Notification.ticket_id == ticket_id).order_by(Notification.id))
    # Only a real assignment is shown, and never the department of a protected ticket.
    department = db.get(Department, ticket.department_id) if ticket.assignee and not ticket.identity_protected else None
    incident = db.get(Incident, ticket.incident_id) if ticket.incident_id else None
    proposed = next((h for h in reversed(history) if h.to_status == "RESOLVED_PENDING_CONFIRMATION"), None)
    rejected = next((h for h in history if h.to_status == "REJECTED"), None)
    return {
        **_brief(ticket),
        "department": department and department.department_name,
        "sla_days": ticket.sla_days if ticket.assignee else None,
        "identity_protected": ticket.identity_protected,
        "resolution_text": ticket.resolution_text,
        "resolution_by": proposed and proposed.actor_type,
        "rejection_reason": rejected and rejected.note,
        "status_history": [{"status": h.to_status, "ts": h.ts.isoformat(), "actor_type": h.actor_type} for h in history],
        "notifications": [
            {"channel": n.channel, "message": n.message, "ts": n.ts.isoformat(), "delivered": n.delivered} for n in sent
        ],
        # A count only, and never for a ticket that is or might be sensitive.
        "incident_summary": {"ticket_count": incident.ticket_count}
        if incident and incident.ticket_count > 1 and not ticket.identity_protected else None,
        # Said only while the ticket has no category: an officer may since have found the right one.
        "out_of_scope_suspected": ticket.out_of_scope_suspected and ticket.category_id is None,
        "can_explain": ticket.status != "SUBMITTED",  # GET .../why; before that the routing is not decided
    }


@router.get("/{ticket_id}/progress")
def progress(ticket_id: str, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    """The pipeline steps for the citizen's own ticket, polled while it is being processed."""
    return pipeline_progress(db, _own_ticket(db, ticket_id, citizen), full=False)


@router.post("/{ticket_id}/confirm")
def confirm_resolution(
    ticket_id: str, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)
) -> dict:
    _own_ticket(db, ticket_id, citizen)
    actor = Actor("CITIZEN", str(citizen.citizen_id))
    db.rollback()  # the tools use their own transactions
    result = update_status(ticket_id, "CLOSED", actor, "The citizen confirmed that the problem is resolved.")
    safely_notify(ticket_id, "TICKET_CLOSED", Actor("AI_SYSTEM", "notifier"))
    return {"ticket_id": ticket_id, **result}


class DisputeIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    reason_text: str = Field(min_length=3, max_length=2000)


@router.post("/{ticket_id}/dispute")
def dispute_resolution(
    ticket_id: str, body: DisputeIn, background: BackgroundTasks, citizen: Citizen = Depends(current_citizen),
    db: Session = Depends(get_db),
) -> dict:
    """The fix did not work: reopen and send it to an officer (spec 8.2, R6)."""
    _own_ticket(db, ticket_id, citizen)
    ticket = set_status(
        db, ticket_id, "REOPENED", actor_type="CITIZEN", actor_id=str(citizen.citizen_id),
        reason="The citizen disputed the resolution.", rule_id="R6_DISPUTE_REOPENED",
    )
    ticket.dispute_count += 1
    # The old assignment is over. `resolution_text` stays, so the officer can see what was disputed.
    ticket.route, ticket.assignee, ticket.resolved_at = "human", None, None
    ticket.priority_label = raise_label(ticket.priority_label, 1)
    db.add(Dispute(ticket_id=ticket_id, reason_text=body.reason_text))
    db.add(Escalation(ticket_id=ticket_id, kind="dispute", reason="The citizen says the problem is not fixed.",
                      level=ticket.escalation_level))
    write_audit(
        db, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), step="citizen:dispute", action="disputed_resolution",
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", rule_id="R6_DISPUTE_REOPENED",
        output={"dispute_number": ticket.dispute_count}, reason="The citizen says the problem is not fixed.",
    )
    db.commit()
    background.add_task(run_dispute, ticket_id)
    return {"ticket_id": ticket_id, "status": "REOPENED"}


@router.get("/{ticket_id}/why")
def why(ticket_id: str, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    ticket = _own_ticket(db, ticket_id, citizen)
    if ticket.status == "SUBMITTED":
        raise HTTPException(409, "the complaint is still being processed")
    return why_card(db, ticket)
