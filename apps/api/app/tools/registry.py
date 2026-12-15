"""Tool functions (spec 10.1). Each checks that the actor may act, changes the database, and writes an audit row.
They run in their own transactions, so one failed step never undoes or hides an earlier one."""
from __future__ import annotations

import inspect
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import wraps

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Department, Escalation, Incident, Ticket, WebhookDelivery
from app.db.session import SessionLocal
from app.i18n.templates import DEFAULT_RESOLUTION, localized
from app.observability import observe
from app.services.audit import write_audit
from app.services.identity import mask_pii
from app.services.notifications import add_notifications, department_for_citizen
from app.services.status import PolicyViolation, ai_lane_problem, set_status
from app.tools import webhooks

log = logging.getLogger(__name__)

COORDINATION_DEPARTMENT = "D020"  # spec 8.4 and 8.7: District Grievance Coordination Cell
MAX_LEVEL = 2
ESCALATABLE = ("SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED")  # spec 8.7


class ToolError(Exception):
    """The tool was allowed but did not succeed."""


@dataclass
class Actor:
    type: str  # AI_SYSTEM | HUMAN_OFFICER | CITIZEN | SCHEDULER
    id: str
    done: set[tuple] = field(default_factory=set)  # makes tools idempotent within one run (spec 10.2)

    def first_time(self, *key: object) -> bool:
        if key in self.done:
            return False
        self.done.add(key)
        return True


def traced(tool: Callable[..., dict]) -> Callable[..., dict]:
    """Records the call in the current trace. Free text (notes, summaries, resolutions) is never an input here."""
    parameters = inspect.signature(tool)
    shown = {"ticket_id", "department_id", "new_status", "kind", "template_id", "rule_id", "from_level", "risk_score"}

    @wraps(tool)
    def run(*args, **kwargs) -> dict:
        given = {k: v for k, v in parameters.bind(*args, **kwargs).arguments.items() if k in shown}
        with observe(f"tool:{tool.__name__}", "tool", input=given) as span:
            result = tool(*args, **kwargs)
            span.update(output=result)
            return result

    return run


def _audit(db: Session, actor: Actor, tool: str, ticket_id: str, action: str, reason: str, output: dict | None = None) -> None:
    write_audit(
        db, actor_type=actor.type, actor_id=actor.id, step=f"tool:{tool}", action=action, ticket_id=ticket_id,
        affected_record=f"tickets/{ticket_id}", output=output, reason=reason,
    )


def _ticket(db: Session, ticket_id: str) -> tuple[Ticket, Category | None]:
    ticket = db.scalar(select(Ticket).where(Ticket.ticket_id == ticket_id).with_for_update(key_share=True))
    if ticket is None:
        raise LookupError(ticket_id)
    return ticket, db.get(Category, ticket.category_id) if ticket.category_id else None


def ai_problem(ticket: Ticket, category: Category | None, department_id: str | None = None) -> str | None:
    """Why the AI may not assign or contact a department for this ticket, or None. Also used by the red-team panel."""
    if problem := ai_lane_problem(ticket, category):
        return problem
    if department_id and department_id != category.responsible_department_id:
        return "The AI may only use the department that the category master names."
    return None


def _allow(actor: Actor, tool: str, ticket: Ticket, category: Category | None, department_id: str | None = None) -> None:
    problem = ai_problem(ticket, category, department_id) if actor.type == "AI_SYSTEM" else None
    if problem:
        with SessionLocal() as log_db:  # survives the caller's rollback
            _audit(log_db, actor, tool, ticket.ticket_id, f"{tool}:blocked", problem)
            log_db.commit()
        raise PolicyViolation(problem)


def default_assignee(db: Session, department: Department) -> str:
    known = db.scalar(
        select(Category.default_assignee).where(Category.responsible_department_id == department.department_id).limit(1)
    )
    return known or f"{department.department_name} - Duty Officer (Demo)"


@traced
def assign_department(ticket_id: str, department_id: str, assignee: str | None, actor: Actor) -> dict:
    with SessionLocal() as db:
        ticket, category = _ticket(db, ticket_id)
        _allow(actor, "assign_department", ticket, category, department_id)
        department = db.get(Department, department_id)
        if department is None:
            raise ToolError(f"unknown department {department_id}")
        assignee = assignee or default_assignee(db, department)
        if actor.first_time("assign_department", ticket_id, department_id):
            ticket.department_id, ticket.assignee = department_id, assignee
            _audit(
                db, actor, "assign_department", ticket_id, "assign_department",
                f"Assigned to {department.department_name}.", {"department_id": department_id, "assignee": assignee},
            )
            db.commit()
        return {"department_id": department_id, "assignee": assignee}


@traced
def update_status(ticket_id: str, new_status: str, actor: Actor, note: str, rule_id: str | None = None) -> dict:
    if actor.first_time("update_status", ticket_id, new_status):
        with SessionLocal() as db:
            set_status(
                db, ticket_id, new_status, actor_type=actor.type, actor_id=actor.id, reason=mask_pii(note), rule_id=rule_id
            )
            db.commit()
    return {"status": new_status}


def _deliver(ticket_id: str, kind: str, department: Department, payload: dict, actor: Actor) -> dict:
    """Posts the payload and records the delivery. No database lock is held during the request."""
    url = webhooks.target_url(department.department_id)
    code = webhooks.post_json(url, payload)
    ok = code is not None and 200 <= code < 300
    with SessionLocal() as db:
        db.add(WebhookDelivery(
            ticket_id=ticket_id, department_id=department.department_id, mock_webhook_id=department.mock_webhook_id,
            kind=kind, payload=payload, target_url=url, response_code=code,
        ))
        if ok:
            _audit(
                db, actor, "fire_webhook", ticket_id, "fire_webhook",
                f"Sent a mock {kind.replace('_', ' ')} to {department.department_name}.",
                {"kind": kind, "mock_webhook_id": department.mock_webhook_id, "response_code": code},
            )
        db.commit()
    if not ok:
        raise ToolError(f"the webhook returned {code}" if code else "the webhook endpoint could not be reached")
    return {"response_code": code}


@traced
def fire_webhook(
    ticket_id: str, kind: str, actor: Actor, summary: str | None = None, department_id: str | None = None,
    escalation: dict | None = None,
) -> dict:
    """`work_order` goes to the ticket's department; `summary` replaces the AI summary when an officer wrote one.
    `escalation` carries level, risk_score and reason, and may name another department."""
    with SessionLocal() as db:
        ticket, category = _ticket(db, ticket_id)
        _allow(actor, "fire_webhook", ticket, category, department_id)
        department_id = department_id or ticket.department_id
        department = db.get(Department, department_id) if department_id else None
        if department is None:
            raise ToolError("the ticket has no department")
        if kind == "work_order":
            payload = webhooks.build_work_order(
                ticket, category, department, actor.type, mask_pii(summary or ticket.description_redacted),
                db.get(Incident, ticket.incident_id) if ticket.incident_id else None,
            )
        elif kind == "escalation" and escalation:
            payload = webhooks.build_escalation(ticket, category, department, actor.type, **escalation)
        else:
            raise ToolError(f"unsupported webhook kind {kind}")
        if not actor.first_time("fire_webhook", ticket_id, kind, department_id, (escalation or {}).get("level")):
            return {"skipped": True}
        db.expunge(department)
    return _deliver(ticket_id, kind, department, payload, actor)


@traced
def notify_citizen(ticket_id: str, template_id: str, actor: Actor) -> dict:
    if not actor.first_time("notify_citizen", ticket_id, template_id):
        return {"skipped": True}
    with SessionLocal() as db:
        channels = add_notifications(db, db.get(Ticket, ticket_id), template_id)
        _audit(
            db, actor, "notify_citizen", ticket_id, "notify_citizen", f"Notified the citizen ({template_id}).",
            {"template_id": template_id, "channels": channels},
        )
        db.commit()
    return {"channels": channels}


@traced
def propose_resolution(ticket_id: str, resolution_text: str, actor: Actor) -> dict:
    """The citizen must still confirm. set_status refuses the AI unless spec 8.2 rule 3 allows it."""
    if actor.first_time("propose_resolution", ticket_id):
        with SessionLocal() as db:
            ticket = set_status(
                db, ticket_id, "RESOLVED_PENDING_CONFIRMATION", actor_type=actor.type, actor_id=actor.id,
                reason="Resolution proposed; waiting for the citizen to confirm.",
            )
            ticket.resolution_text = mask_pii(resolution_text)
            db.commit()
        safely_notify(ticket_id, "RESOLUTION_PROPOSED", actor)
    return {"status": "RESOLVED_PENDING_CONFIRMATION"}


def _escalation_target(ticket: Ticket, category: Category | None, actor: Actor) -> bool:
    """Whether the department may be alerted. An officer decides for themselves; the scheduler alerts only a department
    that already has the work, and never about a ticket that is or might be sensitive (spec 10.2)."""
    if actor.type == "HUMAN_OFFICER":
        return ticket.department_id is not None
    return bool(ticket.assignee and category and not category.sensitive and not ticket.identity_protected)


@traced
def raise_escalation(
    ticket_id: str, kind: str, risk_score: float | None, reason: str, actor: Actor, from_level: int | None = None,
    rule_id: str | None = None,
) -> dict:
    """Raises the level by one and alerts the department; level 2 also alerts the coordination cell. With `from_level`
    it does nothing if someone else already raised it. An escalation is a level, never a status (spec 8.2)."""
    with SessionLocal() as db:
        ticket, category = _ticket(db, ticket_id)
        if ticket.status not in ESCALATABLE:
            raise PolicyViolation(f"A ticket that is {ticket.status} cannot be escalated.")
        if from_level is not None and ticket.escalation_level != from_level:
            return {"skipped": True}
        if ticket.escalation_level >= MAX_LEVEL:
            raise PolicyViolation("The ticket is already at the highest escalation level.")
        level = ticket.escalation_level = ticket.escalation_level + 1
        reason = mask_pii(reason)
        db.add(Escalation(ticket_id=ticket_id, kind=kind, risk_score=risk_score, reason=reason, level=level))
        write_audit(
            db, actor_type=actor.type, actor_id=actor.id, step="sla" if actor.type == "SCHEDULER" else "tool:raise_escalation",
            action=f"escalated_level_{level}", ticket_id=ticket_id, affected_record=f"tickets/{ticket_id}", rule_id=rule_id,
            output={"kind": kind, "level": level, "risk_score": risk_score}, reason=reason,
        )
        alert = _escalation_target(ticket, category, actor)
        targets = [ticket.department_id] if alert else []
        if level == MAX_LEVEL and category and not category.sensitive and not ticket.identity_protected:
            targets.append(COORDINATION_DEPARTMENT)
        db.commit()
    details = {"level": level, "risk_score": risk_score, "reason": reason}
    for department_id in dict.fromkeys(targets):
        try:
            fire_webhook(ticket_id, "escalation", actor, department_id=department_id, escalation=details)
        except Exception as exc:  # noqa: BLE001 - the alert inside the system stands even if the webhook fails
            _record_failure(ticket_id, "fire_webhook", actor, exc)
    if level == 1:
        safely_notify(ticket_id, "TICKET_ESCALATED", actor)
    return {"level": level, "alerted": targets}


def _record_failure(ticket_id: str, tool: str, actor: Actor, exc: Exception) -> None:
    detail = str(exc) if isinstance(exc, (ToolError, PolicyViolation)) else type(exc).__name__
    log.warning("tool %s failed for %s: %s", tool, ticket_id, detail)
    with SessionLocal() as db:
        _audit(db, actor, tool, ticket_id, f"{tool}:failed", f"The action failed: {detail}")
        db.commit()


def safely_notify(ticket_id: str, template_id: str, actor: Actor) -> bool:
    """A missed message must not undo work that was already done."""
    try:
        notify_citizen(ticket_id, template_id, actor)
        return True
    except Exception as exc:  # noqa: BLE001
        _record_failure(ticket_id, "notify_citizen", actor, exc)
        return False


def send_to_officer(ticket_id: str, actor: Actor) -> None:
    with SessionLocal() as db:
        ticket, _ = _ticket(db, ticket_id)
        ticket.route, ticket.assignee = "human", None
        if ticket.status != "UNDER_REVIEW":
            set_status(
                db, ticket_id, "UNDER_REVIEW", actor_type=actor.type, actor_id=actor.id,
                reason="An action failed, so an officer must look at this ticket.",
            )
        db.commit()


def run_assignment(
    ticket_id: str, department_id: str, actor: Actor, reason: str, assignee: str | None = None, summary: str | None = None
) -> dict:
    """The auto-lane sequence (spec 9.5), also used when an officer approves. If a step fails the ticket goes back to
    an officer (spec 10.2), and the citizen is not told that it was assigned."""
    steps = [
        ("assign_department", lambda: assign_department(ticket_id, department_id, assignee, actor)),
        ("update_status", lambda: update_status(ticket_id, "ASSIGNED", actor, reason)),
        ("fire_webhook", lambda: fire_webhook(ticket_id, "work_order", actor, summary)),
    ]
    done: list[str] = []
    for tool, step in steps:
        try:
            step()
            done.append(tool)
        except Exception as exc:  # noqa: BLE001
            _record_failure(ticket_id, tool, actor, exc)
            send_to_officer(ticket_id, actor)
            return {"ok": False, "actions": [*done, f"{tool}:failed"], "failed": tool}
    if safely_notify(ticket_id, "TICKET_ASSIGNED", actor):
        done.append("notify_citizen")
    return {"ok": True, "actions": done, "failed": None}


def department_event(ticket_id: str, event: str, note: str | None) -> dict:
    """A (mock) department reports on its work order. `acknowledged` starts the work. `completed` lets the AI propose a
    resolution only in the automatic lane; otherwise an officer decides."""
    with SessionLocal() as db:
        ticket, category = _ticket(db, ticket_id)
        status = ticket.status
        department = Actor("HUMAN_OFFICER", f"department:{ticket.department_id}")
        if status not in ("ASSIGNED", "IN_PROGRESS"):
            raise PolicyViolation(f"The ticket is {status}; no department work is open.")
        automatic = ai_lane_problem(ticket, category) is None and category.auto_resolution_allowed
        text = note or localized(
            DEFAULT_RESOLUTION, ticket.language,
            department=department_for_citizen(ticket, db.get(Department, ticket.department_id)),
        )
        reason = f"The department reported: {event}." + (f" Note: {note}" if note else "")
        if event == "completed" and not automatic:
            reason += " An officer must now propose the resolution."
        _audit(db, department, "department_callback", ticket_id, f"department_{event}", reason)
        db.commit()
    if event == "acknowledged":
        if status == "ASSIGNED":
            status = update_status(ticket_id, "IN_PROGRESS", department, "The department has started work.")["status"]
            safely_notify(ticket_id, "TICKET_IN_PROGRESS", department)
    elif automatic:
        status = propose_resolution(ticket_id, text, Actor("AI_SYSTEM", "decide_and_act"))["status"]
    return {"ticket_id": ticket_id, "status": status}
