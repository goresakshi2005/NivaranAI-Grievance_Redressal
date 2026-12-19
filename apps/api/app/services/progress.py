"""What the pipeline has done for one ticket, read from its audit rows (docs/DECISIONS.md #110). Read-only."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Category, Department, Ticket

# (name shown to people, audit step). The order is the order the graph runs them in.
STEPS = (("understand", "classify"), ("policy", "policy_gate"), ("recall", "case_memory"), ("duplicates", "dedup"), ("act", "decide"))
RUN_STARTS = ("citizen:confirm", "citizen:dispute")
BEING_PROCESSED = ("SUBMITTED", "REOPENED")


def _facts(db: Session, key: str, row: AuditLog, ticket: Ticket, category: Category | None) -> dict:
    """Small facts for the citizen's own ticket. Never the reasoning text, and never for a restricted ticket."""
    output = row.output or {}
    if key == "understand":
        return {"category": category.subcategory if category else None}
    if key == "policy":
        return {"route": output.get("route")}
    if key == "recall":
        return {"cases": len(row.retrieved_case_ids or [])}
    if key == "duplicates":
        return {"linked": bool(output.get("incident"))}
    department = db.get(Department, ticket.department_id) if ticket.assignee and ticket.department_id else None
    return {"route": output.get("route"), "department": department and department.department_name}


def pipeline_progress(db: Session, ticket: Ticket, *, full: bool) -> dict:
    """`full` is the officer's view, with reasons. Without it, a ticket that is or might be sensitive shows step names
    and states only: no category, no rules, no reasons."""
    rows = db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket.ticket_id).order_by(AuditLog.audit_id)).all()
    start = next((r for r in reversed(rows) if r.step in RUN_STARTS), None)
    dispute = bool(start and start.step == "citizen:dispute")
    latest: dict[str, AuditLog] = {}
    for r in rows:
        if start is None or r.audit_id > start.audit_id:
            latest[r.step] = r
    steps = STEPS[1:] if dispute else STEPS  # a disputed ticket keeps its category
    # The last step writes its row after it has acted, so a changed status alone does not mean the run is over.
    # It is over without that row only when an officer has acted since: the run crashed and a person took over.
    officer_acted = any(step.startswith("officer:") for step in latest)
    finished = "decide" in latest or (officer_acted and ticket.status not in BEING_PROCESSED)
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    restricted = not full and (category is None or category.sensitive or category.identity_hiding or ticket.identity_protected)
    out, running_given = [], False
    for key, step in steps:
        row = latest.get(step)
        if row is not None:
            state = "done"
        elif finished:
            state = "skipped"
        elif not running_given:
            state, running_given = "running", True
        else:
            state = "waiting"
        item: dict = {"key": key, "state": state}
        if row is not None and not restricted:
            item["ok"] = "fail" not in row.action
            item["rules"] = (row.output or {}).get("rules") or ([row.rule_id] if row.rule_id else [])
            item["facts"] = _facts(db, key, row, ticket, category)
            if full:
                item |= {"reason": row.reason, "action": row.action, "ts": row.ts.isoformat(),
                         "confidence": None if row.confidence is None else float(row.confidence)}
        out.append(item)
    return {"ticket_id": ticket.ticket_id, "entry": "dispute" if dispute else "new", "finished": finished,
            "restricted": restricted, "steps": out}
