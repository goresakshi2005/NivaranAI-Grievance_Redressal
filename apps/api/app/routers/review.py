"""Officer review queue and actions (spec 11.4)."""
from __future__ import annotations

import datetime as dt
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
    AuditLog, Category, Citizen, Department, Dispute, Escalation, History, Incident, Notification, StatusHistory, Ticket, WebhookDelivery,
)
from app.db.session import get_db
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.incidents import display_id, unlink
from app.services.priority import LEVELS, terms
from app.services.progress import pipeline_progress
from app.services.reminders import can_close_unconfirmed
from app.services.sla_predictor import risk_label
from app.services.status import PolicyViolation, can_change
from app.tools.registry import Actor, propose_resolution, raise_escalation, run_assignment, safely_notify, update_status


def require_officer(authorization: str = Header(default="")) -> str:
    """Returns the officer's role. Demo auth: two shared tokens (spec 11, 8.8)."""
    given = authorization.encode()
    for role, token in (("officer", settings.OFFICER_API_TOKEN), ("sensitive_reviewer", settings.SENSITIVE_REVIEWER_TOKEN)):
        if token and secrets.compare_digest(given, f"Bearer {token}".encode()):
            return role
    raise HTTPException(401, "officer token required")


router = APIRouter(prefix="/api/review", tags=["review"], dependencies=[Depends(require_officer)])


def _evidence(db: Session, ticket_ids: list[str]) -> dict[str, AuditLog]:
    """The latest case-memory row per ticket: the audit log is where the evidence is kept."""
    rows = db.scalars(select(AuditLog).where(AuditLog.ticket_id.in_(ticket_ids), AuditLog.step == "case_memory").order_by(AuditLog.audit_id))
    return {row.ticket_id: row for row in rows}


def _cases(db: Session, row: AuditLog | None) -> list[dict]:
    if row is None or not row.retrieved_case_ids:
        return []
    found = {h.grievance_id: h for h in db.scalars(select(History).where(History.grievance_id.in_(row.retrieved_case_ids)))}
    similarity = (row.output or {}).get("similarity", {})
    return [
        {
            "grievance_id": i, "category_id": h.category_id, "subcategory": h.subcategory, "complaint_text": h.complaint_text,
            "status": h.status, "resolution_text": h.resolution_text or None, "citizen_feedback": h.citizen_feedback or None,
            "duration_days": (h.resolution_date - h.submission_date).days if h.resolution_date else None,
            "similarity": similarity.get(i),
        }
        for i in row.retrieved_case_ids if (h := found.get(i))
    ]


def _classification(db: Session, ticket_id: str) -> dict | None:
    """Why this category, and what else was considered."""
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket_id, AuditLog.step == "classify")
                    .order_by(AuditLog.audit_id.desc()).limit(1))
    if row is None:
        return None
    others = (row.output or {}).get("alternatives", [])
    names = {c.category_id: c.subcategory for c in db.scalars(
        select(Category).where(Category.category_id.in_([a["category_id"] for a in others])))}
    return {
        "rationale": row.reason, "model": row.model, "by": row.actor_type,
        "alternatives": [a | {"subcategory": names.get(a["category_id"])} for a in others],
        "nearest_departments": (row.output or {}).get("nearest_departments") or [],
    }


def _packet(
    ticket: Ticket, category: Category | None, department: Department | None, incident: Incident | None,
    evidence: AuditLog | None,
) -> dict:
    t = ticket.as_dict()
    return {
        **{k: t[k] for k in (
            "ticket_id", "created_at", "status", "language", "priority_label", "priority_score", "sentiment", "urgency",
            "taluka", "locality", "route", "gate_rule_ids", "identity_protected", "repeat_of", "out_of_scope_suspected",
            "confidence_signals",
        )},
        "category": category and {"id": category.category_id, "name": category.category, "subcategory": category.subcategory},
        # Proposed by the category master; `assignee` stays empty until the ticket is actually assigned.
        "department": department and {"id": department.department_id, "name": department.department_name},
        "assignee": t["assignee"],
        "confidence": t["classification_confidence"],
        "gate_reason_text": " ".join(RULES.get(r, r) for r in ticket.gate_rule_ids)
        + (" An officer is handling it." if ticket.route == "human" and ticket.gate_rule_ids == ["R_AUTO_OK"] else ""),
        "summary": ticket.description_redacted,
        "evidence_summary": (evidence.output or {}).get("evidence") if evidence else None,
        "retrieved_case_ids": evidence.retrieved_case_ids if evidence else [],
        "incident": incident and {
            "id": display_id(incident.incident_id), "count": incident.ticket_count, "confirmed": incident.confirmed_by_officer,
            "title": incident.title,
        },
        "sla": {
            "days": t["sla_days"], "due_at": t["due_at"], "risk_score": t["sla_risk_score"],
            "risk_label": None if t["sla_risk_score"] is None else risk_label(t["sla_risk_score"]),
            "escalation_level": t["escalation_level"],
        },
        "trace_url": t["langfuse_trace_url"],
    }


def _tickets():
    return (
        select(Ticket, Category, Department, Incident)
        .outerjoin(Category, Category.category_id == Ticket.category_id)
        .outerjoin(Department, Department.department_id == Ticket.department_id)
        .outerjoin(Incident, Incident.incident_id == Ticket.incident_id)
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
    rows = db.execute(stmt.order_by(*order, Ticket.ticket_id)).all()
    evidence = _evidence(db, [row[0].ticket_id for row in rows])
    return [_packet(*row, evidence.get(row[0].ticket_id)) for row in rows]


@router.get("/{ticket_id}")
def detail(ticket_id: str, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    row = db.execute(_tickets().where(Ticket.ticket_id == ticket_id)).one_or_none()
    if row is None:
        raise HTTPException(404, "ticket not found")
    ticket: Ticket = row[0]
    evidence = _evidence(db, [ticket_id]).get(ticket_id)
    person = db.get(Citizen, ticket.citizen_id) if ticket.citizen_id else None
    # Contact details are shown only once the category is known not to require identity hiding.
    if ticket.identity_protected:
        citizen: dict | str = "protected (identity-hiding category)"
    elif ticket.category_id is None:
        citizen = "hidden (no category yet, so it may be sensitive)"
    else:
        citizen = {k: getattr(person, k, None) for k in ("display_name", "phone", "email")}
    history = db.scalars(select(StatusHistory).where(StatusHistory.ticket_id == ticket_id).order_by(StatusHistory.id))
    audit = db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id).order_by(AuditLog.audit_id))
    sent = db.scalars(select(Notification).where(Notification.ticket_id == ticket_id).order_by(Notification.id))
    disputes = db.scalars(select(Dispute).where(Dispute.ticket_id == ticket_id).order_by(Dispute.id)).all()
    names = (person.display_name,) if person else ()
    raised = db.scalars(select(Escalation).where(Escalation.ticket_id == ticket_id).order_by(Escalation.id))
    deliveries = db.scalars(select(WebhookDelivery).where(WebhookDelivery.ticket_id == ticket_id).order_by(WebhookDelivery.id))
    return {
        **_packet(*row, evidence),
        "retrieved_cases": _cases(db, evidence),
        "classification": _classification(db, ticket_id),
        "priority_terms": terms(
            row[1].default_priority if row[1] else None, ticket.urgency, ticket.draft["affected_scope"],
            row[3].ticket_count if row[3] else 0,
        ),
        "citizen": citizen,
        "can_reveal_contact": role == "sensitive_reviewer" and isinstance(citizen, str) and person is not None,
        "original_text": None if ticket.identity_protected else ticket.raw_input,
        "rules": [{"id": r, "meaning": RULES.get(r, r)} for r in ticket.gate_rule_ids],
        "status_history": [h.as_dict() for h in history],
        "audit": [a.as_dict() for a in audit],
        "notifications": [n.as_dict() for n in sent],
        "webhooks": [
            # The callback URL holds the signature, so it stays out of the browser.
            w.as_dict() | {"payload": {k: v for k, v in w.payload.items() if k != "callback_url"}} for w in deliveries
        ],
        "escalations": [e.as_dict() for e in raised],
        # The citizen's own words, with contact details masked.
        "disputes": [{"reason": mask_pii(d.reason_text, names), "ts": d.ts.isoformat()} for d in disputes],
        "needs_summary": ticket.description_redacted == NOT_REDACTED,
        "resolution_text": ticket.resolution_text,
        "progress": pipeline_progress(db, ticket, full=True),
        "can_close_unconfirmed": can_close_unconfirmed(ticket, dt.datetime.now(dt.UTC)),
        "demo_mode": settings.DEMO_MODE,
    }


@router.post("/{ticket_id}/reveal-contact")
def reveal_contact(ticket_id: str, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """Contact details of a protected ticket (spec 8.8). Every use is logged, without the details themselves."""
    if role != "sensitive_reviewer":
        raise HTTPException(403, "only a sensitive reviewer may see protected contact details")
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id=role, step="officer:reveal_contact", action="revealed_contact",
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", reason="A sensitive reviewer opened the contact details.",
    )
    db.commit()  # logged before anything is shown
    person = db.get(Citizen, ticket.citizen_id) if ticket.citizen_id else None
    return {k: getattr(person, k, None) for k in ("display_name", "phone", "email")}


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal[
        "approve_assignment", "override_department", "resolve", "reject", "add_note", "set_priority", "escalate",
        "confirm_incident", "unlink_incident", "close_unconfirmed",
    ]
    department_id: str | None = None
    resolution_text: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None


def _need(value: str | None, message: str) -> str:
    if not value:
        raise HTTPException(422, message)
    return value


@router.post("/{ticket_id}/action")
def act(
    ticket_id: str, body: ActionIn, role: str = Depends(require_officer), db: Session = Depends(get_db)
) -> dict:
    """Everything is validated before the first change. The tools then use their own transactions, so this one is
    ended first with a rollback."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    actor = Actor("HUMAN_OFFICER", role)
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
        if status not in ("SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED"):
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

    elif body.action == "close_unconfirmed":
        note = _need(body.note, "write a note")
        if not can_close_unconfirmed(ticket, dt.datetime.now(dt.UTC)):
            raise PolicyViolation(
                "An officer may close an unconfirmed resolution only after the citizen was reminded and "
                f"{2 * settings.CONFIRM_REMINDER_DAYS} days have passed with no answer."
            )
        db.rollback()
        update_status(ticket_id, "CLOSED", actor, note)
        safely_notify(ticket_id, "TICKET_CLOSED_NO_REPLY", Actor("AI_SYSTEM", "notifier"))
        reason = "Closed: the citizen did not answer the proposed resolution or the reminder."

    elif body.action == "reject":
        note = _need(body.note, "give the citizen a reason")
        db.rollback()
        update_status(ticket_id, "REJECTED", actor, note)
        reason = "Rejected the complaint."

    elif body.action == "escalate":
        note = _need(body.note, "give a reason")
        db.rollback()
        result = raise_escalation(ticket_id, "officer", None, note, actor)
        reason, output = f"Escalated to level {result['level']}.", result

    elif body.action == "set_priority":
        new = _need(body.priority, "choose a priority")
        if status in ("CLOSED", "REJECTED"):
            raise PolicyViolation(f"The priority cannot be changed while the ticket is {status}.")
        ticket.priority_label = new
        reason, output = f"Changed the priority from {old_priority} to {new}.", {"from": old_priority, "to": new}

    elif body.action in ("confirm_incident", "unlink_incident"):
        if ticket.incident_id is None:
            raise HTTPException(409, "the ticket is not part of an incident")
        incident = db.get(Incident, ticket.incident_id)
        output = {"incident": display_id(incident.incident_id)}
        if body.action == "confirm_incident":
            incident.confirmed_by_officer = True
            reason = "Confirmed that these tickets are about the same problem."
        else:
            unlink(db, ticket)
            reason = "Removed the ticket from the incident: it is a different problem."

    else:
        reason = _need(body.note, "write a note")

    write_audit(
        db, actor_type=actor.type, actor_id=actor.id, step=f"officer:{body.action}", action=body.action,
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", output=output, reason=reason,
    )
    db.commit()
    db.expire_all()
    return {"ticket_id": ticket_id, "status": db.get(Ticket, ticket_id).status, "warning": warning}
