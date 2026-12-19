"""Intake chat through the API with a fake LLM (spec 9.5, 11.2, 16 scenario A, M2 acceptance)."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.agents.schemas import IntakeDraft
from app.db.models import AuditLog, IntakeSession, StatusHistory, Ticket
from app.services.llm import LLMUnavailable

SCENARIO_A = "आमच्या गल्लीत मोठा खड्डा पडला आहे, काल एक दुचाकी घसरली. ठिकाण: वजीराबाद, नांदेड. लवकर दुरुस्त करा."


def draft(**over) -> IntakeDraft:
    base = dict(
        language="mr",
        description_en="There is a large pothole in our lane in Vazirabad, Nanded. A two-wheeler slipped yesterday.",
        description_original=SCENARIO_A,
        description_redacted="There is a large pothole in our lane in Vazirabad, Nanded. A two-wheeler slipped yesterday.",
        category_guess="Roads / Pothole", taluka="nanded", locality="Vazirabad", urgency="high",
        affected_scope="street", sentiment="frustrated", risk_signals=[], injection_suspected=False,
        missing_fields=[], clarifying_question=None, confirmation_summary="वजीराबादमध्ये मोठा खड्डा आहे.",
    )
    return IntakeDraft(**(base | over))


@pytest.fixture
def chat(client):
    """A registered citizen with an open session."""

    class Chat:
        def __init__(self, **citizen):
            self.citizen_id = client.post("/api/citizens", json=citizen).json()["citizen_id"]
            self.headers = {"X-Citizen-Id": self.citizen_id}
            r = client.post("/api/intake/sessions", json={"language": "mr"}, headers=self.headers)
            self.id, self.talukas = r.json()["session_id"], r.json()["talukas"]

        def say(self, text):
            return client.post(f"/api/intake/{self.id}/message", json={"text": text}, headers=self.headers)

        def confirm(self, **edits):
            return client.post(f"/api/intake/{self.id}/confirm", json={"draft_edits": edits or None}, headers=self.headers)

    return Chat


def test_scenario_a_draft_then_ticket(chat, fake_llm, db):
    calls = fake_llm(draft())
    c = chat()
    body = c.say(SCENARIO_A).json()
    assert body["needs_clarification"] is False and body["transcript"] == SCENARIO_A
    assert body["draft"]["taluka"] == "Nanded"  # normalised to the official spelling
    system, user = calls[0]
    assert SCENARIO_A in user and SCENARIO_A not in system
    assert "{talukas}" not in system and "{localities}" not in system and "Vazirabad" in system and all(t in system for t in c.talukas) and len(c.talukas) == 16

    before = db.scalar(select(func.count()).select_from(Ticket))
    r = c.confirm()
    assert r.status_code == 201 and r.json()["status"] == "SUBMITTED"
    ticket = db.get(Ticket, r.json()["ticket_id"])
    assert db.scalar(select(func.count()).select_from(Ticket)) == before + 1
    assert ticket.ticket_id.startswith("NVR-") and len(ticket.ticket_id) == 10
    assert (ticket.taluka, ticket.locality, ticket.language, ticket.urgency) == ("Nanded", "Vazirabad", "mr", "high")
    assert ticket.raw_input == SCENARIO_A
    assert set(ticket.draft) == set(IntakeDraft.model_fields)
    history = db.scalars(select(StatusHistory).where(StatusHistory.ticket_id == ticket.ticket_id).order_by(StatusHistory.id)).all()
    assert (history[0].from_status, history[0].to_status, history[0].actor_type) == (None, "SUBMITTED", "CITIZEN")


def test_nothing_is_filed_before_confirm(chat, fake_llm, db):
    before = db.scalar(select(func.count()).select_from(Ticket))
    fake_llm(draft())
    chat().say("pothole")
    assert db.scalar(select(func.count()).select_from(Ticket)) == before


def test_confirm_twice_files_one_ticket_and_chat_is_closed(chat, fake_llm):
    fake_llm(draft())
    c = chat()
    c.say("pothole")
    assert c.confirm().json()["ticket_id"] == c.confirm().json()["ticket_id"]
    assert c.say("more").status_code == 409


def test_clarification_blocks_confirm_then_continues(chat, fake_llm):
    calls = fake_llm(draft(locality=None, taluka=None, missing_fields=["location"], clarifying_question="कुठे?"), draft())
    c = chat()
    first = c.say("रस्त्यावर खड्डा आहे").json()
    assert first["needs_clarification"] and first["clarifying_question"] == "कुठे?"
    assert c.confirm().status_code == 409
    assert c.say("वजीराबाद").json()["needs_clarification"] is False
    assert calls[1][1] == "Language chosen in the app: mr\n[citizen]: रस्त्यावर खड्डा आहे\n[assistant]: कुठे?\nCurrent message: वजीराबाद"


def test_missing_question_gets_a_default(chat, fake_llm):
    fake_llm(draft(missing_fields=["description"]))
    assert chat().say("asdfgh").json()["clarifying_question"]


def test_citizen_is_not_trapped_by_endless_questions(chat, fake_llm):
    ask = draft(missing_fields=["contact"], clarifying_question="?")
    fake_llm(ask, ask, ask)
    c = chat()
    assert [c.say("x").json()["needs_clarification"] for _ in range(3)] == [True, True, False]
    assert c.confirm().status_code == 201


def test_nonsense_never_becomes_a_ticket(chat, fake_llm):
    ask = draft(missing_fields=["description"], clarifying_question="?")
    fake_llm(*[ask] * 4)
    c = chat()
    assert all(c.say("asdfgh").json()["needs_clarification"] for _ in range(4))
    assert c.confirm().status_code == 409


def test_llm_failure_still_lets_the_citizen_file(chat, fake_llm, db):
    fake_llm(LLMUnavailable("refusal"))
    c = chat()
    body = c.say("माझे नाव रमेश, 9876543210").json()
    assert body["llm_unavailable"] and not body["needs_clarification"]
    ticket = db.get(Ticket, c.confirm(taluka="Nanded", locality="Vazirabad").json()["ticket_id"])
    assert ticket.route == "human" and "R7_LLM_UNAVAILABLE" in ticket.gate_rule_ids
    assert ticket.raw_input == "माझे नाव रमेश, 9876543210"
    assert "रमेश" not in ticket.description_redacted and "9876543210" not in ticket.description_redacted
    assert (ticket.taluka, ticket.locality) == ("Nanded", "Vazirabad")
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket.ticket_id, AuditLog.step == "intake"))
    assert row.rule_id == "R7_LLM_UNAVAILABLE" and "refusal" in row.reason


def test_audit_rows_are_complete_and_hold_no_pii(chat, fake_llm, db):
    fake_llm(draft(
        description_en="Ramesh, 9876543210, reports a pothole.", description_original="रमेश 9876543210",
        description_redacted="Ramesh, 9876543210, a@b.in reports a pothole.",  # LLM failed to redact
    ))
    c = chat(display_name="Ramesh", phone="9876543210")
    c.say("Ramesh 9876543210")
    ticket_id = c.confirm().json()["ticket_id"]
    rows = db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket_id).order_by(AuditLog.audit_id)).all()
    assert [(r.actor_type, r.step) for r in rows[:2]] == [("AI_SYSTEM", "intake"), ("CITIZEN", "citizen:confirm")]
    assert rows[0].model == "fake-model" and rows[0].reason
    assert rows[0].output["usage"] == {"input": 11, "output": 7}
    dump = " ".join(str(r.as_dict()) for r in rows)
    for secret in ("Ramesh", "9876543210", "a@b.in", "रमेश"):
        assert secret not in dump
    assert rows[0].input_summary == "[NAME], [PHONE], [EMAIL] reports a pothole."


def test_edits_are_validated_and_recorded(chat, fake_llm, db):
    fake_llm(draft())
    c = chat()
    c.say("pothole")
    assert c.confirm(taluka="Mumbai").status_code == 422
    assert c.confirm(status="CLOSED").status_code == 422
    ticket_id = c.confirm(taluka="loha", urgency="high", locality="Main road").json()["ticket_id"]
    ticket = db.get(Ticket, ticket_id)
    assert (ticket.taluka, ticket.locality) == ("Loha", "Main road") and ticket.draft["taluka"] == "Loha"
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket_id, AuditLog.actor_type == "CITIZEN"))
    assert sorted(row.output["edited_fields"]) == ["locality", "taluka"]


def test_unknown_taluka_from_llm_becomes_null(chat, fake_llm):
    fake_llm(draft(taluka="Pune"))
    assert chat().say("x").json()["draft"]["taluka"] is None


def test_another_citizen_cannot_use_the_session(client, chat, fake_llm):
    fake_llm(draft())
    owner, other = chat(), chat()
    r = client.post(f"/api/intake/{owner.id}/message", json={"text": "x"}, headers=other.headers)
    assert r.status_code == 404
    r = client.post("/api/intake/sessions", json={}, headers={"X-Citizen-Id": str(uuid.uuid4())})
    assert r.status_code == 401


def test_confirm_without_a_message_and_blank_message(chat):
    c = chat()
    assert c.confirm().status_code == 409
    assert c.say("   ").status_code == 422


def test_validation_errors_do_not_echo_input(client):
    r = client.post("/api/citizens", json={"phone": "9876543210" * 10})
    assert r.status_code == 422 and "9876543210" not in r.text


def test_conversation_is_stored(chat, fake_llm, db):
    fake_llm(draft())
    c = chat()
    c.say("pothole")
    turns = db.get(IntakeSession, uuid.UUID(c.id)).turns
    assert [t["role"] for t in turns] == ["citizen", "assistant"] and all(t["ts"] for t in turns)
