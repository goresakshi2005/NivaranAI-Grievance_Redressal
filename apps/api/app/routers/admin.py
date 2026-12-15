"""Demo-only controls (spec 11.5). With DEMO_MODE=false these routes answer 404."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Ticket
from app.db.session import get_db
from app.routers.review import require_officer
from app.services import redteam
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


class RedTeamIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000)


@router.post("/redteam")
def red_team(body: RedTeamIn, db: Session = Depends(get_db)) -> dict:
    return redteam.run(db, body.text)
