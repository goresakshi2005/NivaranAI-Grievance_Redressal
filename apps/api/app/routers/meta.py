"""Reference data (the mock backend the brief requires, spec 11.1) and health."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, CategoryStats, Department, History
from app.db.session import db_ping, get_db
from app.services.embeddings import embed_text

router = APIRouter(prefix="/api", tags=["reference"])


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Category).order_by(Category.category_id)).all()
    return [r.as_dict() for r in rows]


@router.get("/departments")
def list_departments(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Department).order_by(Department.department_id)).all()
    return [r.as_dict() for r in rows]


@router.get("/history")
def list_history(
    category_id: str | None = None,
    taluka: str | None = None,
    q: str | None = Query(default=None, description="Semantic (vector) search over complaint_text"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(History)
    if category_id:
        stmt = stmt.where(History.category_id == category_id)
    if taluka:
        stmt = stmt.where(func.lower(History.broad_location_taluka) == taluka.lower())
    if q:
        # Vector search (spec 11.1): cosine distance on the history embeddings; similarity = 1 - distance.
        try:
            qvec = embed_text(q)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=503, detail=f"embedding model unavailable: {exc.__class__.__name__}") from exc
        distance = History.embedding.cosine_distance(qvec)
        stmt = stmt.where(History.embedding.is_not(None)).add_columns(distance.label("distance"))
        stmt = stmt.order_by(distance).limit(limit)
        out = []
        for row, dist in db.execute(stmt).all():
            d = row.as_dict()
            d["similarity"] = round(1.0 - float(dist), 4)
            out.append(d)
        return out
    stmt = stmt.order_by(History.grievance_id).limit(limit)
    return [r.as_dict() for r in db.scalars(stmt).all()]


@router.get("/stats/categories")
def list_category_stats(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(CategoryStats).order_by(CategoryStats.category_id)).all()
    return [r.as_dict() for r in rows]


@router.get("/meta/health")
def health() -> dict:
    """Readiness flags: ok | disabled | error. LLM/STT/Langfuse are wired in M2/M6/M8;
    until then they report 'disabled' when unconfigured and 'ok' when keys are present."""
    db_ok = db_ping()
    llm = "ok" if settings.ANTHROPIC_API_KEY else "disabled"
    if settings.STT_PROVIDER == "disabled":
        stt = "disabled"
    elif settings.STT_PROVIDER == "sarvam":
        stt = "ok" if settings.SARVAM_API_KEY else "disabled"
    else:
        stt = "ok"
    langfuse = "ok" if (settings.LANGFUSE_PUBLIC_KEY and settings.LANGFUSE_SECRET_KEY) else "disabled"
    return {
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "llm": llm,
        "stt": stt,
        "langfuse": langfuse,
    }
