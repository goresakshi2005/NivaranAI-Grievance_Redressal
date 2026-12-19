"""SLA board, predictor and hotspots for officers and supervisors (spec 11.5, 12.2)."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graph import run_ticket
from app.agents.schemas import IntakeDraft
from app.config import settings
from app.db.models import Category, CategoryStats, Department, StatusHistory, Ticket
from app.db.session import get_db
from app.routers.review import require_officer
from app.services.audit import write_audit
from app.services.incidents import FINISHED
from app.services.priority import priority
from app.services.reminders import awaiting_confirmation, days_waiting
from app.services.sla_predictor import COORDINATION_CATEGORY, Hotspot, assess_open_tickets, find_hotspots, run_predictor
from app.services.status import next_ticket_id

router = APIRouter(prefix="/api/sla", tags=["sla"], dependencies=[Depends(require_officer)])


def _topic(category: Category) -> str:
    return f"{category.category} / {category.subcategory}"


def _open_case(db: Session, spot: Hotspot, category: Category) -> str | None:
    """The coordination case already opened for this hotspot, if any."""
    rows = db.scalars(select(Ticket).where(
        Ticket.category_id == COORDINATION_CATEGORY, Ticket.locality == spot.locality, Ticket.status.not_in(FINISHED)))
    return next((t.ticket_id for t in rows if t.draft["category_guess"] == _topic(category)), None)


@router.get("/board")
def board(db: Session = Depends(get_db)) -> dict:
    now = dt.datetime.now(dt.UTC)
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    names = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    breach = {s.category_id: float(s.breach_rate) for s in db.scalars(select(CategoryStats))}
    tickets, departments = [], {}
    for t, risk in assess_open_tickets(db, now):
        category = categories.get(t.category_id)
        tickets.append({
            "ticket_id": t.ticket_id, "status": t.status, "category": category and category.subcategory,
            "department": names.get(t.department_id), "taluka": t.taluka, "locality": t.locality,
            "created_at": t.created_at.isoformat(), "due_at": t.due_at and t.due_at.isoformat(), "sla_days": t.sla_days,
            "sla_used": risk.elapsed, "overdue": risk.overdue, "risk_score": risk.score, "risk_label": risk.label,
            "escalation_level": t.escalation_level,
        })
        d = departments.setdefault(t.department_id, {
            "department": names.get(t.department_id, "None"), "open": 0, "high_risk": 0, "overdue": 0, "waiting_for_officer": 0,
            "load": risk.load})
        d["open"] += 1
        d["high_risk"] += risk.label == "HIGH"
        d["overdue"] += risk.overdue
        d["waiting_for_officer"] += t.assignee is None
    hotspots = []
    for spot in find_hotspots(db, now):
        category = categories[spot.category_id]
        hotspots.append({
            "category_id": spot.category_id, "category": category.subcategory, "taluka": spot.taluka, "locality": spot.locality,
            "count": len(spot.tickets), "ticket_ids": [t.ticket_id for t in spot.tickets], "newest_ticket_id": spot.newest.ticket_id,
            "sensitive": category.sensitive or category.identity_hiding, "coordination_case": _open_case(db, spot, category),
        })
    slowest = sorted(breach, key=lambda i: -breach[i])[:5]
    return {
        "tickets": sorted(tickets, key=lambda t: (-t["escalation_level"], -t["risk_score"], -t["sla_used"])),
        "hotspots": hotspots,
        "departments": sorted(departments.values(), key=lambda d: (-d["overdue"], -d["high_risk"], -d["open"])),
        "slowest_categories": [{"category": categories[i].subcategory, "past_breach_rate": breach[i]} for i in slowest],
        "escalates_at": {"risk_score": settings.SLA_RISK_ESCALATE_AT, "sla_used": settings.SLA_ESCALATE_MIN_ELAPSED},
        # Resolved, reminded once, still no answer: an officer may close these (the scheduler never does).
        "awaiting_confirmation": [
            {"ticket_id": t.ticket_id, "department": names.get(t.department_id), "resolved_at": t.resolved_at.isoformat(),
             "reminded_at": t.confirm_reminded_at.isoformat(), "days_waiting": round(days_waiting(t, now), 1)}
            for t in awaiting_confirmation(db, now)
        ],
        "confirm_reminder_days": settings.CONFIRM_REMINDER_DAYS,
        "hotspot_rule": {"count": settings.RECURRENCE_MIN_COUNT, "days": settings.RECURRENCE_WINDOW_DAYS},
    }


@router.post("/run")
def run_now() -> dict:
    return run_predictor()


class CaseIn(BaseModel):
    ticket_id: str


@router.post("/coordination-case", status_code=201)
def raise_coordination_case(body: CaseIn, background: BackgroundTasks, db: Session = Depends(get_db)) -> dict:
    """"Raise coordination case": one new ticket about the hotspot that contains `ticket_id`. The original tickets
    stay as they are."""
    spot = next((s for s in find_hotspots(db, dt.datetime.now(dt.UTC)) if body.ticket_id in {t.ticket_id for t in s.tickets}), None)
    if spot is None:
        raise HTTPException(409, "this ticket is not part of a hotspot")
    category = db.get(Category, spot.category_id)
    if category.sensitive or category.identity_hiding:
        raise HTTPException(409, "sensitive complaints are handled one by one, not in a shared case")
    if db.get(Category, COORDINATION_CATEGORY) is None:
        raise HTTPException(409, "the category master has no coordination category")
    if existing := _open_case(db, spot, category):
        raise HTTPException(409, f"a coordination case is already open: {existing}")
    ids = ", ".join(t.ticket_id for t in spot.tickets)
    text = (f"Repeated problem: {len(spot.tickets)} complaints about {category.subcategory} in {spot.locality} within "
            f"{settings.RECURRENCE_WINDOW_DAYS} days. Related tickets: {ids}.")
    draft = IntakeDraft(
        language="en", description_en=text, description_original=text, description_redacted=text, category_guess=_topic(category),
        taluka=spot.taluka, locality=spot.locality, urgency="medium", affected_scope="locality", sentiment="calm",
        risk_signals=[], injection_suspected=False, missing_fields=[], clarifying_question=None, confirmation_summary=text,
    )
    ticket_id = next_ticket_id(db)
    score, label = priority(None, draft.urgency, draft.affected_scope)
    db.add(Ticket(
        ticket_id=ticket_id, citizen_id=None, language="en", input_mode="text", raw_input=text, description_en=text,
        description_redacted=text, draft=draft.model_dump(), route="human", gate_rule_ids=["R0_NO_CATEGORY"], status="SUBMITTED",
        priority_label=label, priority_score=score, sentiment=draft.sentiment, urgency=draft.urgency, taluka=spot.taluka,
        locality=spot.locality,
    ))
    db.flush()
    db.add(StatusHistory(ticket_id=ticket_id, to_status="SUBMITTED", actor_type="HUMAN_OFFICER", actor_id="officer",
                         note="Coordination case raised for a hotspot"))
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id="officer", step="officer:coordination_case", action="raised_coordination_case",
        ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", output={"tickets": [t.ticket_id for t in spot.tickets]},
        reason=f"Raised for {len(spot.tickets)} repeated complaints.",
    )
    db.commit()
    background.add_task(run_ticket, ticket_id, None, COORDINATION_CATEGORY)
    return {"ticket_id": ticket_id}
