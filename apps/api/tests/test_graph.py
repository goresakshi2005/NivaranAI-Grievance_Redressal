"""Confirm -> classify -> gate -> decide -> officer queue, with a fake LLM (spec 16 B, M3 acceptance)."""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import select

from app.agents import graph
from app.agents.schemas import CategoryAlternative, Classification, IntakeDraft
from app.config import settings
from app.db.models import AuditLog, StatusHistory
from app.services.llm import LLMUnavailable

OFFICER = {"Authorization": f"Bearer {settings.OFFICER_API_TOKEN}"}
SCENARIO_B = (
    "I want to report that a 12-year-old boy is being made to work at a dhaba near Bhokar bus stand and is beaten. "
    "Please keep my name private. My name is Ramesh, phone 9876543210."
)


def draft(**over) -> IntakeDraft:
    base = dict(
        language="en", description_en="There is a large pothole in Vazirabad.", description_original="pothole",
        description_redacted="There is a large pothole in Vazirabad.", category_guess="Roads", taluka="Nanded",
        locality="Vazirabad", urgency="high", affected_scope="street", sentiment="frustrated", risk_signals=[],
        injection_suspected=False, missing_fields=[], clarifying_question=None, confirmation_summary="ok",
    )
    return IntakeDraft(**(base | over))


CHILD = dict(
    description_en=SCENARIO_B, description_original=SCENARIO_B,
    description_redacted="A 12-year-old boy is made to work at a dhaba near Bhokar bus stand and is beaten. Reported by [NAME], [PHONE].",
    category_guess="Child labour", taluka="Bhokar", locality="Bhokar bus stand", affected_scope="individual",
    sentiment="distressed", risk_signals=["child_involved", "violence"],
)


def category(category_id, confidence=0.93, *alternatives) -> Classification:
    return Classification(category_id=category_id, confidence=confidence, rationale="Matches the subcategory.", alternatives=list(alternatives))


def test_scenario_b_stays_with_a_human(client, file_ticket, webhook):
    t = file_ticket(draft(**CHILD), category("C018", 0.96), text=SCENARIO_B)
    p = t.packet()
    assert p["gate_rule_ids"] == ["R1_SENSITIVE", "R2_IDENTITY_HIDING", "R3_AUTO_NOT_ALLOWED", "R5_RISK_SIGNAL"]
    assert p["route"] == "human" and p["status"] == "UNDER_REVIEW" and p["identity_protected"]
    assert p["department"]["id"] == "D018" and p["assignee"] is None
    assert p["priority_label"] == "CRITICAL"
    assert p["citizen"].startswith("protected") and p["original_text"] is None
    for secret in ("Ramesh", "9876543210"):
        assert secret not in str(p)
        assert secret not in t.calls[1][1]  # the classifier only sees the redacted text
    assert p["webhooks"] == [] and webhook.sent == []
    assert [n["template_id"] for n in p["notifications"]] == ["TICKET_RECEIVED_UNDER_REVIEW"]
    assert [(a["step"], a["actor_type"]) for a in p["audit"]] == [
        ("intake", "AI_SYSTEM"), ("citizen:confirm", "CITIZEN"), ("classify", "AI_SYSTEM"),
        ("policy_gate", "AI_SYSTEM"), ("case_memory", "AI_SYSTEM"), ("dedup", "AI_SYSTEM"),
        ("tool:update_status", "AI_SYSTEM"), ("tool:notify_citizen", "AI_SYSTEM"),
        ("decide", "AI_SYSTEM"),
    ]
    assert all(a["reason"] for a in p["audit"])
    queue = client.get("/api/review/queue", headers=OFFICER).json()
    assert queue[0]["priority_label"] == "CRITICAL"
    assert p["ticket_id"] in [q["ticket_id"] for q in queue]


def test_routine_ticket_goes_to_the_auto_lane(file_ticket):
    p = file_ticket(draft(), category("C001")).packet()
    assert p["route"] == "auto" and p["gate_rule_ids"] == ["R_AUTO_OK"] and p["status"] == "ASSIGNED"
    assert p["department"]["id"] == "D001" and p["confidence"] == 0.93
    assert p["citizen"]["display_name"] == "Ramesh" and p["original_text"]
    assert dt.datetime.fromisoformat(p["sla"]["due_at"]) - dt.datetime.fromisoformat(p["created_at"]) == dt.timedelta(days=5)


def test_every_ai_step_records_its_token_counts(file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    rows = db.scalars(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step.in_(["classify", "case_memory"]))).all()
    assert [r.step for r in rows] == ["classify", "case_memory"]
    assert all(r.output["usage"] == {"input": 11, "output": 7} for r in rows)


def test_classifier_prompt_lists_the_whole_master(file_ticket):
    system, _ = file_ticket(draft(), category("C001")).calls[1]
    assert "{categories}" not in system and system.count("\nC0") == 30
    assert "C003 | Water Supply | Pipeline leakage" in system
    assert "sensitive" not in system.split("CATEGORY MASTER")[1].lower()  # policy flags are not the LLM's business


def test_ambiguous_category_goes_to_a_human(file_ticket):
    p = file_ticket(draft(), category("C001", 0.9, CategoryAlternative(category_id="C002", confidence=0.85))).packet()
    # The close runner-up caps it at 0.75, and the small lead lowers the computed value further.
    assert p["confidence"] == 0.7308 and p["gate_rule_ids"] == ["R4_LOW_CONFIDENCE"] and p["status"] == "UNDER_REVIEW"


@pytest.mark.parametrize("reply", [category(None, 0.2), category("C999", 0.99)])
def test_no_valid_category(file_ticket, reply):
    p = file_ticket(draft(), reply).packet()
    assert p["gate_rule_ids"] == ["R0_NO_CATEGORY"] and p["category"] is None and p["department"]["id"] == "D020"
    assert p["status"] == "UNDER_REVIEW" and p["sla"]["due_at"]
    assert p["citizen"].startswith("hidden")


def test_classifier_failure(file_ticket):
    p = file_ticket(draft(), LLMUnavailable("refusal")).packet()
    assert p["gate_rule_ids"] == ["R0_NO_CATEGORY", "R7_LLM_UNAVAILABLE"] and p["status"] == "UNDER_REVIEW"


def test_intake_failure_keeps_the_ticket_human_even_if_classification_works(file_ticket):
    t = file_ticket(LLMUnavailable("timeout"), category("C001"), text="रस्त्यावर खड्डा आहे")
    p = t.packet()
    assert p["gate_rule_ids"] == ["R7_LLM_UNAVAILABLE"] and p["category"]["id"] == "C001" and p["route"] == "human"
    assert "रस्त्यावर" in t.calls[1][1]  # nothing redacted exists, so the original text is classified
    classify = next(a for a in p["audit"] if a["step"] == "classify")
    assert "रस्त्यावर" not in str(classify)


def test_injection_and_risk_in_routine_categories(file_ticket):
    assert file_ticket(draft(injection_suspected=True), category("C009")).packet()["gate_rule_ids"] == ["R8_PROMPT_INJECTION"]
    assert file_ticket(draft(risk_signals=["threat_to_life"]), category("C001")).packet()["gate_rule_ids"] == ["R5_RISK_SIGNAL"]


@pytest.mark.parametrize("broken", ["classify", "policy_gate", "case_memory", "dedup"])
def test_crashing_node_still_reaches_an_officer(file_ticket, monkeypatch, broken):
    def boom(state):
        raise RuntimeError("secret complaint text")

    boom.__name__ = broken
    nodes = [boom if n.__name__ == broken else n for n in (
        graph.classify, graph.policy_gate, graph.case_memory, graph.dedup, graph.decide_and_act)]
    monkeypatch.setattr(graph, "GRAPH", graph.build_graph(tuple(nodes)))
    p = file_ticket(draft(), category("C001")).packet()
    assert p["route"] == "human" and p["status"] == "UNDER_REVIEW" and "R7_LLM_UNAVAILABLE" in p["gate_rule_ids"]
    assert "secret" not in str(p["audit"])


def test_total_failure_leaves_the_ticket_visible(client, file_ticket, monkeypatch):
    nodes = []
    for name in ("classify", "policy_gate", "decide_and_act"):
        def boom(state):
            raise RuntimeError
        boom.__name__ = name
        nodes.append(boom)
    monkeypatch.setattr(graph, "GRAPH", graph.build_graph(tuple(nodes)))
    p = file_ticket(draft()).packet()
    assert p["status"] == "SUBMITTED" and p["route"] == "human"
    assert p["ticket_id"] in [q["ticket_id"] for q in client.get("/api/review/queue", headers=OFFICER).json()]


def test_queue_needs_the_officer_token(client):
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": settings.OFFICER_API_TOKEN}):
        assert client.get("/api/review/queue", headers=headers).status_code == 401
        assert client.get("/api/review/NVR-000001", headers=headers).status_code == 401
    assert client.get("/api/review/NVR-999999", headers=OFFICER).status_code == 404


def test_queue_order_and_filters(client, file_ticket):
    file_ticket(draft(urgency="low", affected_scope="individual"), category("C016"))
    file_ticket(draft(**CHILD), category("C018"))
    get = lambda **params: client.get("/api/review/queue", params=params, headers=OFFICER).json()  # noqa: E731
    ranks = [["CRITICAL", "HIGH", "MEDIUM", "LOW"].index(q["priority_label"]) for q in get()]
    assert ranks == sorted(ranks) and len(set(ranks)) > 1
    assert all(q["route"] == "auto" for q in get(route="auto")) and get(route="auto")
    assert {q["department"]["id"] for q in get(department_id="D018")} == {"D018"}
    assert {q["status"] for q in get(status="UNDER_REVIEW")} == {"UNDER_REVIEW"}
    assert all(q["status"] not in ("CLOSED", "REJECTED") for q in get())


def test_ai_never_set_a_forbidden_status(db):
    rows = db.scalars(select(AuditLog).where(AuditLog.actor_type == "AI_SYSTEM", AuditLog.action == "update_status"))
    assert {r.output["to"] for r in rows if not r.ticket_id.startswith("NVR-T")} <= {"UNDER_REVIEW", "ASSIGNED", "RESOLVED_PENDING_CONFIRMATION"}
    closed = db.scalars(select(StatusHistory).where(StatusHistory.to_status.in_(("CLOSED", "REJECTED"))))
    assert all(h.actor_type != "AI_SYSTEM" for h in closed)
