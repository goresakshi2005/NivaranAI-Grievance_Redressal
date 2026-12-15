"""Officer review queue (spec 11.4). Read-only in M3; officer actions need the M4 tools."""
from __future__ import annotations

import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.agents.nodes.policy_gate import RULES
from app.config import settings
from app.db.models import AuditLog, Category, Citizen, Department, StatusHistory, Ticket
from app.db.session import get_db
from app.services.priority import LEVELS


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
        "gate_reason_text": " ".join(RULES.get(r, r) for r in ticket.gate_rule_ids),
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
        citizen = "hidden until the complaint has a category"
    else:
        person = db.get(Citizen, ticket.citizen_id) if ticket.citizen_id else None
        citizen = {k: getattr(person, k, None) for k in ("display_name", "phone", "email")}
    history = db.scalars(select(StatusHistory).where(StatusHistory.ticket_id == ticket_id).order_by(StatusHistory.id))
    audit = db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id).order_by(AuditLog.audit_id))
    return {
        **_packet(*row),
        "citizen": citizen,
        "original_text": None if ticket.identity_protected else ticket.raw_input,
        "rules": [{"id": r, "meaning": RULES.get(r, r)} for r in ticket.gate_rule_ids],
        "status_history": [h.as_dict() for h in history],
        "audit": [a.as_dict() for a in audit],
        "notifications": [],  # M4
        "webhooks": [],
    }
