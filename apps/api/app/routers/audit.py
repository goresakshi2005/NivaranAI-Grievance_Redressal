"""Global audit log for officers (spec 11.5)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog
from app.db.session import get_db
from app.routers.review import require_officer

router = APIRouter(prefix="/api/audit", tags=["audit"], dependencies=[Depends(require_officer)])


@router.get("")
def list_audit(
    ticket_id: str | None = None, actor_type: Literal["AI_SYSTEM", "HUMAN_OFFICER", "CITIZEN", "SCHEDULER"] | None = None,
    problems: bool = Query(default=False, description="only blocked or failed actions"),
    limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db),
) -> list[dict]:
    """Newest first."""
    stmt = select(AuditLog)
    if ticket_id:
        stmt = stmt.where(AuditLog.ticket_id == ticket_id)
    if actor_type:
        stmt = stmt.where(AuditLog.actor_type == actor_type)
    if problems:
        stmt = stmt.where(or_(AuditLog.action.like("%:blocked"), AuditLog.action.like("%failed")))
    return [row.as_dict() for row in db.scalars(stmt.order_by(AuditLog.audit_id.desc()).limit(limit))]
