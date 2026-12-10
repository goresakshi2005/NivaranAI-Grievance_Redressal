"""Embed `history.complaint_text` into `history.embedding` (spec 3.2 use (a), M1). Idempotent: only rows
whose embedding is NULL are processed, so restarts are fast. CLI: `python -m app.seed.embed_history`."""
from __future__ import annotations

import logging
import time

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import History
from app.services.embeddings import embed_texts

log = logging.getLogger(__name__)


def embed_missing_history(db: Session, batch_size: int = 64) -> int:
    pending = db.execute(
        select(History.grievance_id, History.complaint_text).where(History.embedding.is_(None)).order_by(History.grievance_id)
    ).all()
    if not pending:
        return 0
    t0 = time.time()
    done = 0
    for i in range(0, len(pending), batch_size):
        chunk = pending[i : i + batch_size]
        vectors = embed_texts([text for _, text in chunk], batch_size=batch_size)
        for (gid, _), vec in zip(chunk, vectors):
            db.execute(update(History).where(History.grievance_id == gid).values(embedding=vec))
        db.commit()
        done += len(chunk)
    log.info("embedded %d history rows in %.1fs", done, time.time() - t0)
    return done


def history_embedding_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(History).where(History.embedding.is_not(None))) or 0


if __name__ == "__main__":
    from app.db.session import SessionLocal

    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as s:
        print({"embedded_now": embed_missing_history(s), "total_with_embedding": history_embedding_count(s)})
