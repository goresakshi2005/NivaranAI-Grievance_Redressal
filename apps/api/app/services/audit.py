"""Audit log writer (spec 10.3). Callers pass redacted text only; a regex mask runs here as a last line."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.db.models import AuditLog
from app.observability import current_trace_id
from app.services.identity import mask_pii


def _mask(value: Any) -> Any:
    if isinstance(value, str):
        return mask_pii(value)
    if isinstance(value, dict):
        return {k: _mask(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v) for v in value]
    return value


def write_audit(
    db: Session, *, actor_type: str, actor_id: str, step: str, action: str, reason: str,
    ticket_id: str | None = None, model: str | None = None, input_summary: str | None = None,
    output: dict | None = None, confidence: float | None = None, rule_id: str | None = None,
    retrieved_case_ids: list[str] | None = None, affected_record: str | None = None, trace_id: str | None = None,
) -> AuditLog:
    """Adds the row to the caller's transaction; the caller commits."""
    row = AuditLog(
        actor_type=actor_type, actor_id=actor_id, step=step, action=action, reason=mask_pii(reason),
        ticket_id=ticket_id, model=model, input_summary=_mask(input_summary), output=_mask(output),
        confidence=confidence, rule_id=rule_id, retrieved_case_ids=retrieved_case_ids,
        affected_record=affected_record, trace_id=trace_id or current_trace_id(),
    )
    db.add(row)
    return row
