"""Machine-made observations for officers: surges, quiet areas, problems reported again."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Insight
from app.db.session import get_db
from app.routers.review import require_officer
from app.services.audit import write_audit
from app.services.insights import run_insights

router = APIRouter(prefix="/api/insights", tags=["insights"])


def open_insights(db: Session, limit: int = 50) -> list[dict]:
    rows = db.scalars(select(Insight).where(Insight.dismissed.is_(False)).order_by(Insight.created_at.desc(), Insight.id.desc()).limit(limit))
    return [r.as_dict() for r in rows]


@router.get("", dependencies=[Depends(require_officer)])
def list_open(db: Session = Depends(get_db)) -> list[dict]:
    return open_insights(db)


@router.post("/run", dependencies=[Depends(require_officer)])
def run_now() -> dict:
    return run_insights()


@router.post("/{insight_id}/dismiss")
def dismiss(insight_id: int, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    row = db.get(Insight, insight_id)
    if row is None:
        raise HTTPException(404, "insight not found")
    if not row.dismissed:
        row.dismissed = True
        write_audit(db, actor_type="HUMAN_OFFICER", actor_id=role, step="officer:dismiss_insight", action="dismiss_insight",
                    affected_record=f"insights/{insight_id}", output={"kind": row.kind}, reason=f"Dismissed the {row.kind.replace('_', ' ')} note.")
        db.commit()
    return {"id": insight_id, "dismissed": True}
