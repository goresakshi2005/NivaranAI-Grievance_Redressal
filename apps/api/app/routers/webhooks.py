"""Mock department endpoints (spec 11.5, 14)."""
from __future__ import annotations

import hmac
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.models import Department, Ticket
from app.db.session import get_db
from app.tools.registry import department_event
from app.tools.webhooks import callback_signature

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


@router.post("/mock/{department_id}")
def mock_receiver(department_id: str, payload: dict, db: Session = Depends(get_db)) -> dict:
    """Stands in for a department's system. The sender records the payload and response in `webhook_deliveries`."""
    if db.get(Department, department_id) is None:
        raise HTTPException(404, "unknown department")
    return {"received": True, "work_order_id": f"WO-{department_id}-{payload.get('ticket_id', 'unknown')}"}


class CallbackIn(BaseModel):
    ticket_id: str
    event: Literal["acknowledged", "completed"]
    note: str | None = Field(default=None, max_length=1000)


@router.post("/department-callback")
def department_callback(body: CallbackIn, sig: str = Query(default=""), db: Session = Depends(get_db)) -> dict:
    """The work order carries this URL with its signature, so a stranger cannot report a ticket as done."""
    if not hmac.compare_digest(sig.encode(), callback_signature(body.ticket_id).encode()):
        raise HTTPException(401, "invalid callback signature")
    if db.get(Ticket, body.ticket_id) is None:
        raise HTTPException(404, "ticket not found")
    db.rollback()  # the tools use their own transactions
    return department_event(body.ticket_id, body.event, body.note)
