"""Status rules (spec 8.2, 17.1): what the AI may never do, and that every change or blocked attempt is logged."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.db.models import AuditLog, Category, StatusHistory, Ticket
from app.services.status import TRANSITIONS, PolicyViolation, set_status

AI = dict(actor_type="AI_SYSTEM", actor_id="test", reason="test")
OFFICER = dict(actor_type="HUMAN_OFFICER", actor_id="officer", reason="test")


@pytest.fixture
def make(db):
    count = iter(range(1, 1000))

    def _make(sensitive: bool | None = False, route="auto", status="SUBMITTED") -> str:
        category = None if sensitive is None else db.scalar(select(Category).where(Category.sensitive == sensitive).limit(1))
        ticket_id = f"NVR-T{next(count):05d}"
        db.add(Ticket(
            ticket_id=ticket_id, language="en", input_mode="text", raw_input="x", description_en="x",
            description_redacted="x", draft={}, category_id=category and category.category_id, route=route,
            gate_rule_ids=["R_AUTO_OK"], status=status, priority_label="LOW", priority_score=1, sentiment="calm", urgency="low",
        ))
        db.commit()
        created.append(ticket_id)
        return ticket_id

    created: list[str] = []
    yield _make
    db.rollback()
    for model in (AuditLog, StatusHistory, Ticket):
        for row in db.scalars(select(model).where(model.ticket_id.in_(created))):
            db.delete(row)
        db.commit()


@pytest.mark.parametrize("target", ["CLOSED", "REJECTED"])
@pytest.mark.parametrize("start", sorted(TRANSITIONS))
def test_ai_never_closes_or_rejects(db, make, start, target):
    ticket_id = make(status=start)
    with pytest.raises(PolicyViolation):
        set_status(db, ticket_id, target, **AI)


@pytest.mark.parametrize("sensitive", [True, None])
@pytest.mark.parametrize("target", sorted(set(TRANSITIONS) - {"UNDER_REVIEW"}))
def test_ai_may_only_send_sensitive_or_unclassified_to_review(db, make, sensitive, target):
    ticket_id = make(sensitive=sensitive, route="auto")  # even if the route were wrong
    with pytest.raises(PolicyViolation):
        set_status(db, ticket_id, target, **AI)
    db.rollback()
    assert db.get(Ticket, ticket_id).status == "SUBMITTED"
    set_status(db, ticket_id, "UNDER_REVIEW", **AI)
    assert db.get(Ticket, ticket_id).status == "UNDER_REVIEW"


def test_ai_may_act_only_in_the_auto_lane(db, make):
    set_status(db, make(route="auto"), "ASSIGNED", **AI)
    with pytest.raises(PolicyViolation):
        set_status(db, make(route="human"), "ASSIGNED", **AI)


def test_ai_resolution_needs_the_master_to_allow_it(db, make):
    ticket_id = make(status="IN_PROGRESS")
    category = db.get(Category, db.get(Ticket, ticket_id).category_id)
    category.auto_resolution_allowed = False  # never committed
    with pytest.raises(PolicyViolation, match="automatic resolution"):
        set_status(db, ticket_id, "RESOLVED_PENDING_CONFIRMATION", **AI)
    category.auto_resolution_allowed = True
    set_status(db, ticket_id, "RESOLVED_PENDING_CONFIRMATION", **AI)


def test_blocked_attempt_is_logged_even_after_rollback(db, make):
    ticket_id = make(sensitive=True)
    db.get(Ticket, ticket_id).priority_score = 99  # the caller holds unsaved changes on the same ticket
    with pytest.raises(PolicyViolation):
        set_status(db, ticket_id, "CLOSED", **AI)
    db.rollback()
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket_id))
    assert row.action == "update_status:blocked" and row.output == {"from": "SUBMITTED", "to": "CLOSED"}
    assert db.scalar(select(StatusHistory).where(StatusHistory.ticket_id == ticket_id)) is None


def test_valid_change_writes_history_and_audit_and_keeps_other_changes(db, make):
    ticket_id = make()
    db.get(Ticket, ticket_id).priority_score = 42
    set_status(db, ticket_id, "REJECTED", **OFFICER)
    db.commit()
    db.expire_all()
    ticket = db.get(Ticket, ticket_id)
    assert ticket.status == "REJECTED" and ticket.priority_score == 42
    history = db.scalar(select(StatusHistory).where(StatusHistory.ticket_id == ticket_id))
    assert (history.from_status, history.to_status, history.actor_type) == ("SUBMITTED", "REJECTED", "HUMAN_OFFICER")
    assert db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket_id)).action == "update_status"


def test_citizen_may_only_answer_a_proposed_resolution(db, make):
    citizen = dict(actor_type="CITIZEN", actor_id="c", reason="test")
    with pytest.raises(PolicyViolation):
        set_status(db, make(status="UNDER_REVIEW"), "CLOSED", **citizen)
    set_status(db, make(status="RESOLVED_PENDING_CONFIRMATION"), "REOPENED", **citizen)


def test_finished_tickets_stay_finished(db, make):
    for status in ("CLOSED", "REJECTED"):
        with pytest.raises(PolicyViolation):
            set_status(db, make(status=status), "UNDER_REVIEW", **OFFICER)
