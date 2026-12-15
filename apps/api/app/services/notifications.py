"""Citizen notifications (spec 10.4, 14): static templates only. Email and WhatsApp are simulated unless SMTP is
switched on. Protected tickets are notified in the app only, where nobody else in the household sees them."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Citizen, Department, Notification, Ticket
from app.i18n.templates import NEUTRAL_DEPARTMENT, NOTIFICATIONS, localized

log = logging.getLogger(__name__)


def department_for_citizen(ticket: Ticket, department: Department | None) -> str:
    if ticket.identity_protected or department is None:
        return localized(NEUTRAL_DEPARTMENT, ticket.language)
    return department.department_name


def _send_email(address: str, ticket_id: str, message: str) -> bool:
    mail = EmailMessage()
    try:
        mail["From"], mail["To"], mail["Subject"] = settings.NOTIFY_FROM, address, f"Nivaran AI: {ticket_id}"
        mail.set_content(message)
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
            smtp.starttls()
            if settings.SMTP_USER:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(mail)
        return True
    except (OSError, ValueError, smtplib.SMTPException) as exc:
        log.warning("email for %s failed: %s", ticket_id, type(exc).__name__)
        return False


def add_notifications(db: Session, ticket: Ticket, template_id: str) -> list[str]:
    """Adds one row per channel to the caller's transaction and returns the channels used."""
    department = db.get(Department, ticket.department_id) if ticket.department_id else None
    message = localized(
        NOTIFICATIONS[template_id], ticket.language, ticket_id=ticket.ticket_id, sla_days=ticket.sla_days,
        department=department_for_citizen(ticket, department), status=ticket.status,
    )
    channels = {"app": True}
    citizen = db.get(Citizen, ticket.citizen_id) if ticket.citizen_id else None
    # An unclassified ticket might turn out to be sensitive, so it is treated the same way.
    if citizen and not ticket.identity_protected and ticket.category_id:
        if citizen.email:
            if settings.SMTP_ENABLED:
                channels["email"] = _send_email(citizen.email, ticket.ticket_id, message)
            else:
                channels["email_simulated"] = True
        if citizen.phone:
            channels["whatsapp_simulated"] = True
    for channel, delivered in channels.items():
        db.add(Notification(
            ticket_id=ticket.ticket_id, channel=channel, language=ticket.language, template_id=template_id,
            message=message, delivered=delivered,
        ))
    return list(channels)
