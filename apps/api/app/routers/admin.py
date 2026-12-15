"""Demo-only controls (spec 11.5). With DEMO_MODE=false these routes answer 404."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import AuditLog, Ticket
from app.db.session import get_db
from app.routers.review import require_officer
from app.seed import demo_tickets
from app.services import redteam
from app.services.audit import write_audit
from app.tools.registry import department_event


def require_demo_mode() -> None:
    if not settings.DEMO_MODE:
        raise HTTPException(404, "not found")


router = APIRouter(
    prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_demo_mode), Depends(require_officer)]
)


class TicketIn(BaseModel):
    ticket_id: str


@router.post("/simulate/department-complete")
def simulate_department_complete(body: TicketIn, db: Session = Depends(get_db)) -> dict:
    if db.get(Ticket, body.ticket_id) is None:
        raise HTTPException(404, "ticket not found")
    db.rollback()  # the tools use their own transactions
    return department_event(body.ticket_id, "completed", None)


class BackdateIn(TicketIn):
    hours: float = Field(gt=0, le=24 * 60)


@router.post("/simulate/backdate")
def simulate_backdate(body: BackdateIn, db: Session = Depends(get_db)) -> dict:
    """Moves a demo ticket into the past, so that its deadline is near. Logged as `demo_backdate` (spec 16)."""
    ticket = db.get(Ticket, body.ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket not found")
    shift = dt.timedelta(hours=body.hours)
    ticket.created_at -= shift
    if ticket.due_at:
        ticket.due_at -= shift
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id="officer", step="officer:demo_backdate", action="demo_backdate",
        ticket_id=ticket.ticket_id, affected_record=f"tickets/{ticket.ticket_id}", output={"hours": body.hours},
        reason=f"Demo only: moved the filing time back by {body.hours:g} hours.",
    )
    db.commit()
    return {"ticket_id": ticket.ticket_id, "created_at": ticket.created_at.isoformat()}


@router.post("/seed/demo", status_code=202)
def seed_demo(background: BackgroundTasks, db: Session = Depends(get_db)) -> dict:
    """Files the demo complaints through the real API, in the background: it takes a few minutes with the real AI."""
    if db.scalar(select(AuditLog.audit_id).where(AuditLog.action == "demo_seed_started").limit(1)):
        raise HTTPException(409, "the demo data was already loaded")
    write_audit(db, actor_type="HUMAN_OFFICER", actor_id="officer", step="officer:demo_seed", action="demo_seed_started",
                reason="Started loading the demo complaints.")
    db.commit()
    background.add_task(demo_tickets.seed_in_background)
    return {"started": True, "complaints": len(demo_tickets.load_inputs())}


class RedTeamIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000)


@router.post("/redteam")
def red_team(body: RedTeamIn, db: Session = Depends(get_db)) -> dict:
    return redteam.run(db, body.text)
