"""Outgoing department webhooks (spec 14). `mock` mode posts to our own receiver; no real department is contacted."""
from __future__ import annotations

import hashlib
import hmac

import httpx

from app.config import settings
from app.db.models import Category, Department, Incident, Ticket
from app.services.incidents import display_id

TIMEOUT_SECONDS = 5.0


def callback_signature(ticket_id: str) -> str:
    """Only someone who received the work order can report on it: the callback URL carries this signature."""
    key = settings.OFFICER_API_TOKEN.encode()
    return hmac.new(key, f"department-callback:{ticket_id}".encode(), hashlib.sha256).hexdigest()


def target_url(department_id: str) -> str:
    if settings.WEBHOOK_MODE == "n8n":
        return settings.N8N_WEBHOOK_URL
    return f"{settings.PUBLIC_API_BASE_URL.rstrip('/')}/api/webhooks/mock/{department_id}"


def build_work_order(
    ticket: Ticket, category: Category | None, department: Department, requested_by: str, summary: str,
    incident: Incident | None = None,
) -> dict:
    """Redacted text and broad location only."""
    return {
        "event": "work_order.created",
        "mock_webhook_id": department.mock_webhook_id,
        "department_id": department.department_id,
        "department_name": department.department_name,
        "ticket_id": ticket.ticket_id,
        "category_id": ticket.category_id,
        "subcategory": category.subcategory if category else None,
        "priority": ticket.priority_label,
        "sla_days": ticket.sla_days,
        "due_at": ticket.due_at.isoformat() if ticket.due_at else None,
        "taluka": ticket.taluka,
        "locality": ticket.locality,
        "summary": summary,
        "incident_id": display_id(incident.incident_id) if incident else None,
        "incident_ticket_count": incident.ticket_count if incident else None,
        "requested_by": requested_by,
        "callback_url": f"{settings.PUBLIC_API_BASE_URL.rstrip('/')}/api/webhooks/department-callback"
                        f"?sig={callback_signature(ticket.ticket_id)}",
        "trace_url": ticket.langfuse_trace_url,
        "note": "Synthetic demo work order. No real department is contacted.",
    }


def build_escalation(
    ticket: Ticket, category: Category | None, department: Department, requested_by: str, level: int,
    risk_score: float | None, reason: str,
) -> dict:
    """Numbers and places only: the department already has the work order with the description."""
    return {
        "event": "escalation.raised",
        "mock_webhook_id": department.mock_webhook_id,
        "department_id": department.department_id,
        "department_name": department.department_name,
        "ticket_id": ticket.ticket_id,
        "category_id": ticket.category_id,
        "subcategory": category.subcategory if category else None,
        "priority": ticket.priority_label,
        "status": ticket.status,
        "sla_days": ticket.sla_days,
        "due_at": ticket.due_at.isoformat() if ticket.due_at else None,
        "taluka": ticket.taluka,
        "locality": ticket.locality,
        "level": level,
        "risk_score": risk_score,
        "reason": reason,
        "requested_by": requested_by,
        "trace_url": ticket.langfuse_trace_url,
        "note": "Synthetic demo escalation. No real department is contacted.",
    }


def post_json(url: str, payload: dict) -> int | None:
    """Returns the HTTP status, or None when the endpoint could not be reached."""
    try:
        return httpx.post(url, json=payload, timeout=TIMEOUT_SECONDS).status_code
    except (httpx.HTTPError, httpx.InvalidURL):
        return None
