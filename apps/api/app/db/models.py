"""SQLAlchemy ORM models mirroring app/db/schema.sql (spec section 7). The SQL file is what creates
the tables; these classes are the typed view used by the application code."""
from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIM = 384


class Base(DeclarativeBase):
    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for c in self.__table__.columns:  # type: ignore[attr-defined]
            if c.name == "embedding":
                continue
            v = getattr(self, c.name)
            if isinstance(v, Decimal):
                v = float(v)
            elif isinstance(v, uuid.UUID):
                v = str(v)
            elif isinstance(v, (dt.datetime, dt.date)):
                v = v.isoformat()
            out[c.name] = v
        return out


# --- 1. reference tables -----------------------------------------------------------------------

class Category(Base):
    __tablename__ = "categories"
    category_id: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    subcategory: Mapped[str] = mapped_column(Text, nullable=False)
    responsible_department_id: Mapped[str] = mapped_column(Text, nullable=False)
    responsible_department: Mapped[str] = mapped_column(Text, nullable=False)
    default_assignee: Mapped[str] = mapped_column(Text, nullable=False)
    sla_days: Mapped[int] = mapped_column(Integer, nullable=False)
    sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False)
    identity_hiding: Mapped[bool] = mapped_column(Boolean, nullable=False)
    default_priority: Mapped[str] = mapped_column(Text, nullable=False)
    auto_resolution_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    policy_note: Mapped[str] = mapped_column(Text, nullable=False)


class Department(Base):
    __tablename__ = "departments"
    department_id: Mapped[str] = mapped_column(Text, primary_key=True)
    department_name: Mapped[str] = mapped_column(Text, nullable=False)
    service_scope: Mapped[str] = mapped_column(Text, nullable=False)
    jurisdiction_type: Mapped[str] = mapped_column(Text, nullable=False)
    jurisdiction_mapping: Mapped[str] = mapped_column(Text, nullable=False)
    contact_email_demo: Mapped[str] = mapped_column(Text, nullable=False)
    contact_channel: Mapped[str] = mapped_column(Text, nullable=False)
    mock_webhook_id: Mapped[str] = mapped_column(Text, nullable=False)
    is_real_contact: Mapped[bool] = mapped_column(Boolean, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class History(Base):
    __tablename__ = "history"
    grievance_id: Mapped[str] = mapped_column(Text, primary_key=True)
    complaint_text: Mapped[str] = mapped_column(Text, nullable=False)
    category_id: Mapped[str] = mapped_column(Text, ForeignKey("categories.category_id"), nullable=False)
    category: Mapped[str | None] = mapped_column(Text)
    subcategory: Mapped[str | None] = mapped_column(Text)
    department_id: Mapped[str] = mapped_column(Text, ForeignKey("departments.department_id"), nullable=False)
    broad_location_taluka: Mapped[str] = mapped_column(Text, nullable=False)
    broad_location_locality: Mapped[str] = mapped_column(Text, nullable=False)
    submission_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    resolution_date: Mapped[dt.date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    resolution_text: Mapped[str | None] = mapped_column(Text)
    citizen_feedback: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str | None] = mapped_column(Text)
    sla_days: Mapped[int | None] = mapped_column(Integer)
    sensitive: Mapped[bool | None] = mapped_column(Boolean)
    identity_hiding: Mapped[bool | None] = mapped_column(Boolean)
    resolution_actor: Mapped[str | None] = mapped_column(Text)
    ai_auto_closed: Mapped[bool | None] = mapped_column(Boolean)
    data_origin: Mapped[str | None] = mapped_column(Text)
    embedding = mapped_column(Vector(EMBEDDING_DIM))


# --- 2. statistics -------------------------------------------------------------------------------

class CategoryStats(Base):
    __tablename__ = "category_stats"
    category_id: Mapped[str] = mapped_column(Text, ForeignKey("categories.category_id"), primary_key=True)
    n_resolved: Mapped[int] = mapped_column(Integer, nullable=False)
    median_days: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    p80_days: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    breach_rate: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    auto_close_rate: Mapped[Decimal] = mapped_column(Numeric, nullable=False)


# --- 3. operational tables ------------------------------------------------------------------------

class Citizen(Base):
    __tablename__ = "citizens"
    citizen_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    preferred_language: Mapped[str] = mapped_column(Text, nullable=False, default="en")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    consent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    consent_version: Mapped[str | None] = mapped_column(Text)
    erased_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class Ticket(Base):
    __tablename__ = "tickets"
    ticket_id: Mapped[str] = mapped_column(Text, primary_key=True)
    citizen_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("citizens.citizen_id"))
    language: Mapped[str] = mapped_column(Text, nullable=False)
    input_mode: Mapped[str] = mapped_column(Text, nullable=False)
    raw_input: Mapped[str] = mapped_column(Text, nullable=False)
    description_en: Mapped[str] = mapped_column(Text, nullable=False)
    description_redacted: Mapped[str] = mapped_column(Text, nullable=False)
    draft: Mapped[dict] = mapped_column(JSONB, nullable=False)
    category_id: Mapped[str | None] = mapped_column(Text, ForeignKey("categories.category_id"))
    classification_confidence: Mapped[Decimal | None] = mapped_column(Numeric)
    route: Mapped[str] = mapped_column(Text, nullable=False)
    gate_rule_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    priority_label: Mapped[str] = mapped_column(Text, nullable=False)
    priority_score: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    sentiment: Mapped[str] = mapped_column(Text, nullable=False)
    urgency: Mapped[str] = mapped_column(Text, nullable=False)
    taluka: Mapped[str | None] = mapped_column(Text)
    locality: Mapped[str | None] = mapped_column(Text)
    department_id: Mapped[str | None] = mapped_column(Text, ForeignKey("departments.department_id"))
    assignee: Mapped[str | None] = mapped_column(Text)
    incident_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    sla_days: Mapped[int | None] = mapped_column(Integer)
    due_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    sla_risk_score: Mapped[Decimal | None] = mapped_column(Numeric)
    escalation_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    identity_protected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    embedding = mapped_column(Vector(EMBEDDING_DIM))
    langfuse_trace_id: Mapped[str | None] = mapped_column(Text)
    langfuse_trace_url: Mapped[str | None] = mapped_column(Text)
    resolution_text: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    dispute_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    confidence_signals: Mapped[dict | None] = mapped_column(JSONB)
    out_of_scope_suspected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    repeat_of: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[Decimal | None] = mapped_column(Numeric)
    lon: Mapped[Decimal | None] = mapped_column(Numeric)
    transcript_corrected: Mapped[str | None] = mapped_column(Text)
    confirm_reminded_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class Incident(Base):
    __tablename__ = "incidents"
    incident_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    category_id: Mapped[str] = mapped_column(Text, ForeignKey("categories.category_id"), nullable=False)
    taluka: Mapped[str | None] = mapped_column(Text)
    locality: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    first_seen_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ticket_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="OPEN")
    confirmed_by_officer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class IncidentLink(Base):
    __tablename__ = "incident_links"
    incident_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("incidents.incident_id"), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(Text, ForeignKey("tickets.ticket_id"), primary_key=True)
    similarity: Mapped[Decimal | None] = mapped_column(Numeric)
    linked_by: Mapped[str] = mapped_column(Text, nullable=False)
    linked_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_log"
    audit_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str | None] = mapped_column(Text, ForeignKey("tickets.ticket_id"))
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor_type: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str | None] = mapped_column(Text)
    step: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    input_summary: Mapped[str | None] = mapped_column(Text)
    output: Mapped[dict | None] = mapped_column(JSONB)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric)
    rule_id: Mapped[str | None] = mapped_column(Text)
    retrieved_case_ids: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    affected_record: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    trace_id: Mapped[str | None] = mapped_column(Text)


class StatusHistory(Base):
    __tablename__ = "status_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str | None] = mapped_column(Text, ForeignKey("tickets.ticket_id"))
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str] = mapped_column(Text, nullable=False)
    actor_type: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str | None] = mapped_column(Text, ForeignKey("tickets.ticket_id"))
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(Text, nullable=False)
    template_id: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    delivered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str | None] = mapped_column(Text, ForeignKey("tickets.ticket_id"))
    department_id: Mapped[str | None] = mapped_column(Text, ForeignKey("departments.department_id"))
    mock_webhook_id: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    target_url: Mapped[str] = mapped_column(Text, nullable=False)
    response_code: Mapped[int | None] = mapped_column(Integer)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Escalation(Base):
    __tablename__ = "escalations"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str | None] = mapped_column(Text, ForeignKey("tickets.ticket_id"))
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    risk_score: Mapped[Decimal | None] = mapped_column(Numeric)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Dispute(Base):
    __tablename__ = "disputes"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str | None] = mapped_column(Text, ForeignKey("tickets.ticket_id"))
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IntakeSession(Base):
    __tablename__ = "intake_sessions"
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    citizen_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    language: Mapped[str | None] = mapped_column(Text)
    turns: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    draft: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- 4. phase 2 additions ---------------------------------------------------------------------------

class Insight(Base):
    __tablename__ = "insights"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[dict] = mapped_column(JSONB, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[Decimal | None] = mapped_column(Numeric)
    made_by: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    dismissed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Attachment(Base):
    __tablename__ = "attachments"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str | None] = mapped_column(Text, ForeignKey("tickets.ticket_id"))
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    mime: Mapped[str] = mapped_column(Text, nullable=False)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[str] = mapped_column(Text, nullable=False)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WorkOrder(Base):
    __tablename__ = "work_orders"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str | None] = mapped_column(Text, ForeignKey("tickets.ticket_id"))
    department_id: Mapped[str | None] = mapped_column(Text, ForeignKey("departments.department_id"))
    status: Mapped[str] = mapped_column(Text, nullable=False, default="ISSUED")
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EvalRun(Base):
    __tablename__ = "eval_runs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False)
    progress: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    result: Mapped[dict | None] = mapped_column(JSONB)
