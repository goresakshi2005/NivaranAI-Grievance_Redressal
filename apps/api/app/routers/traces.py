"""Public list of trace links (spec 11.5, 13). No login: this is the observability link given to the judges. It holds
ticket numbers, routes and rules only."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Ticket
from app.db.session import get_db

router = APIRouter(prefix="/api/traces", tags=["traces"])
MAX_ROWS = 200


@router.get("")
def list_traces(db: Session = Depends(get_db)) -> list[dict]:
    if not settings.LANGFUSE_TRACES_PUBLIC:
        return []
    rows = db.scalars(
        select(Ticket).where(Ticket.langfuse_trace_url.is_not(None)).order_by(Ticket.created_at.desc()).limit(MAX_ROWS)
    )
    return [
        {"ticket_id": t.ticket_id, "trace_url": t.langfuse_trace_url, "route": t.route, "primary_rule": t.gate_rule_ids[0],
         "created_at": t.created_at.isoformat()}
        for t in rows
    ]
