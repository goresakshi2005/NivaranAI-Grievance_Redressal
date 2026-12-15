"""Officer review queue and actions (spec 11.4). Incident actions come in M5, escalation in M7."""
from __future__ import annotations

import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.agents.nodes.intake import NOT_REDACTED
from app.agents.nodes.policy_gate import RULES
from app.config import settings
from app.db.models import (
    AuditLog, Category, Citizen, Department, Notification, StatusHistory, Ticket, WebhookDelivery,
)
from app.db.session import get_db
from app.services.audit import write_audit
from app.services.priority import LEVELS
from app.services.status import PolicyViolation, can_change
from app.tools.registry import Actor, propose_resolution, run_assignment, update_status


def require_officer(authorization: str = Header(default="")) -> None:
    expected = f"Bearer {settings.OFFICER_API_TOKEN}"
    if not settings.OFFICER_API_TOKEN or not secrets.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(401, "officer token required")


router = APIRouter(prefix="/api/review", tags=["review"], dependencies=[Depends(require_officer)])


def _packet(ticket: Ticket, category: Category | None, department: Department | None) -> dict:
    t = ticket.as_dict()
    return {
        **{k: t[k] for k in (
            "ticket_id", "created_at", "status", "language", "priority_label", "priority_score", "sentiment", "urgency",
            "taluka", "locality", "route", "gate_rule_ids", "identity_protected",
        )},
        "category": category and {"id": category.category_id, "name": category.category, "subcategory": category.subcategory},
        # Proposed by the category master; `assignee` stays empty until the ticket is actually assigned.
        "department": department and {"id": department.department_id, "name": department.department_name},
        "assignee": t["assignee"],
        "confidence": t["classification_confidence"],
        "gate_reason_text": " ".join(RULES.get(r, r) for r in ticket.gate_rule_ids)
        + (" An officer is handling it." if ticket.route == "human" and ticket.gate_rule_ids == ["R_AUTO_OK"] else ""),
        "summary": ticket.description_redacted,
        "evidence_summary": None,  # M5
        "retrieved_cases": [],
        "incident": None,
        "sla": {
            "days": t["sla_days"], "due_at": t["due_at"], "risk_score": t["sla_risk_score"], "risk_label": None,  # M7
            "escalation_level": t["escalation_level"],
        },
        "trace_url": t["langfuse_trace_url"],
    }


def _tickets():
    return (
        select(Ticket, Category, Department)
        .outerjoin(Category, Category.category_id == Ticket.category_id)
        .outerjoin(Department, Department.department_id == Ticket.department_id)
    )


@router.get("/queue")
def queue(
    status: str | None = None, department_id: str | None = None, priority: str | None = None,
    route: Literal["auto", "human"] | None = None, sort: Literal["priority", "oldest", "newest"] = "priority",
    db: Session = Depends(get_db),
) -> list[dict]:
    """Every open ticket in both lanes, so nothing is hidden from officers. Pass `status` to see finished ones."""
    stmt = _tickets()
    stmt = stmt.where(Ticket.status == status) if status else stmt.where(Ticket.status.not_in(("CLOSED", "REJECTED")))
    if department_id:
        stmt = stmt.where(Ticket.department_id == department_id)
    if priority:
        stmt = stmt.where(Ticket.priority_label == priority)
    if route:
        stmt = stmt.where(Ticket.route == route)
    rank = case({label: i for i, label in enumerate(LEVELS)}, value=Ticket.priority_label, else_=-1)
    order = {
        "priority": (rank.desc(), Ticket.priority_score.desc(), Ticket.created_at),
        "oldest": (Ticket.created_at,),
        "newest": (Ticket.created_at.desc(),),
    }[sort]
    return [_packet(*row) for row in db.execute(stmt.order_by(*order, Ticket.ticket_id)).all()]


@router.get("/{ticket_id}")
def detail(ticket_id: str, db: Session = Depends(get_db)) -> dict:
    row = db.execute(_tickets().where(Ticket.ticket_id == ticket_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "ticket not found")
    ticket: Ticket = row[0]
    # Contact details are shown only once the category is known not to require identity hiding.
    if ticket.identity_protected:
        citizen: dict | str = "protected (identity-hiding category)"
    elif ticket.category_id is None:
        citizen = "hidden (no category yet, so it may be sensitive)"
    else:
        person = db.get(Citizen, ticket.citizen_id) if ticket.citizen_id else None
        citizen = {k: getattr(person, k, None) for k in ("display_name", "phone", "email")}
    history = db.scalars(select(StatusHistory).where(StatusHistory.ticket_id == ticket_id).order_by(StatusHistory.id))
    audit = db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id).order_by(AuditLog.audit_id))
    sent = db.scalars(select(Notification).where(Notification.ticket_id == ticket_id).order_by(Notification.id))
    deliveries = db.scalars(select(WebhookDelivery).where(WebhookDelivery.ticket_id == ticket_id).order_by(WebhookDelivery.id))
    return {
        **_packet(*row),
        "citizen": citizen,
        "original_text": None if ticket.identity_protected else ticket.raw_input,
        "rules": [{"id": r, "meaning": RULES.get(r, r)} for r in ticket.gate_rule_ids],
        "status_history": [h.as_dict() for h in history],
        "audit": [a.as_dict() for a in audit],
        "notifications": [n.as_dict() for n in sent],
        "webhooks": [
            # The callback URL holds the signature, so it stays out of the browser.
            w.as_dict() | {"payload": {k: v for k, v in w.payload.items() if k != "callback_url"}} for w in deliveries
        ],
        "needs_summary": ticket.description_redacted == NOT_REDACTED,
        "resolution_text": ticket.resolution_text,
        "demo_mode": settings.DEMO_MODE,
    }


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["approve_assignment", "override_department", "resolve", "reject", "add_note", "set_priority"]
    department_id: str | None = None
    resolution_text: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None


def _need(value: str | None, message: str) -> str:
    if not value:
        raise HTTPException(422, message)
    return value


@router.post("/{ticket_id}/action")
def act(ticket_id: str, body: ActionIn, db: Session = Depends(get_db)) -> dict:
    """Everything is validated before the first change. The tools then use their own transactions, so this one is
    ended first with a rollback."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    actor = Actor("HUMAN_OFFICER", "officer")
    status, old_priority, old_department = ticket.status, ticket.priority_label, ticket.department_id
    no_summary = ticket.description_redacted == NOT_REDACTED
    warning = None
    output: dict | None = None

    if body.action == "approve_assignment":
        department_id = _need(body.department_id or old_department, "choose a department first")
        if db.get(Department, department_id) is None:
            raise HTTPException(422, "unknown department")
        if no_summary:
            _need(body.note, "write a short summary for the department: the AI could not prepare one")
        if not can_change(status, "ASSIGNED"):
            raise PolicyViolation(f"{status} cannot change to ASSIGNED.")
        db.rollback()
        result = run_assignment(
            ticket_id, department_id, actor, "An officer approved the assignment.",
            summary=body.note if no_summary else None,
        )
        reason, output = "Approved the assignment.", {"department_id": department_id, "actions": result["actions"]}
        if not result["ok"]:
            reason = f"Approved the assignment, but the step {result['failed']} failed."
            warning = f"The step {result['failed']} failed. The ticket is back in review and you can try again."

    elif body.action == "override_department":
        department = db.get(Department, _need(body.department_id, "choose a department"))
        if department is None:
            raise HTTPException(422, "unknown department")
        if status not in ("SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS"):
            raise PolicyViolation(f"The department cannot be changed while the ticket is {status}.")
        reason = f"Changed the proposed department to {department.department_name}."
        output = {"from": old_department, "to": body.department_id}
        db.rollback()
        if status != "UNDER_REVIEW":
            update_status(ticket_id, "UNDER_REVIEW", actor, "An officer changed the department.")
        ticket = db.get(Ticket, ticket_id)
        ticket.department_id, ticket.assignee, ticket.route = body.department_id, None, "human"

    elif body.action == "resolve":
        text = _need(body.resolution_text, "describe the resolution")
        db.rollback()
        propose_resolution(ticket_id, text, actor)
        reason = "Proposed a resolution to the citizen."

    elif body.action == "reject":
        note = _need(body.note, "give the citizen a reason")
        db.rollback()
        update_status(ticket_id, "REJECTED", actor, note)
        reason = "Rejected the complaint."

    elif body.action == "set_priority":
        new = _need(body.priority, "choose a priority")
        if status in ("CLOSED", "REJECTED"):
            raise PolicyViolation(f"The priority cannot be changed while the ticket is {status}.")
        ticket.priority_label = new
        reason, output = f"Changed the priority from {old_priority} to {new}.", {"from": old_priority, "to": new}

    else:
        reason = _need(body.note, "write a note")

    write_audit(
        db, actor_type=actor.type, actor_id=actor.id, step=f"officer:{body.action}", action=body.action,
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", output=output, reason=reason,
    )
    db.commit()
    db.expire_all()
    return {"ticket_id": ticket_id, "status": db.get(Ticket, ticket_id).status, "warning": warning}
