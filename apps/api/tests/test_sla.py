"""Risk scoring, escalation, hotspots and the SLA board (spec 8.7, 16 C, 17.1)."""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import select, text

from app.config import settings
from app.db.models import AuditLog, Escalation, Ticket
from app.services import sla_predictor
from app.services.sla_predictor import assess, risk_label, run_predictor
from app.tools import registry
from tests.test_graph import CHILD, OFFICER, category, draft

NOW = dt.datetime(2026, 12, 15, 12, tzinfo=dt.UTC)


def ago(days: float) -> dt.datetime:
    return NOW - dt.timedelta(days=days)


# --- the formula -----------------------------------------------------------------------------------------------

def test_formula_values():
    r = assess(ago(2), 5, 4.0, 0.2, NOW)  # 0.5*0.4 + 0.35*0.8 + 0.15*0.2
    assert r.score == pytest.approx(0.51) and r.label == "MEDIUM" and r.elapsed == 0.4 and not r.overdue
    assert assess(ago(0), 10, 1.0, 0.0, NOW).label == "LOW"
    assert assess(ago(30), 5, 4.0, 1.0, NOW).score == 1.0  # clamped
    assert assess(ago(5.01), 5, 1.0, 0, NOW).overdue


def test_risk_grows_with_age():
    scores = [assess(ago(d), 5, 4.0, 0.2, NOW).score for d in (0, 1, 2, 3, 4, 5)]
    assert scores == sorted(scores) and scores[0] < scores[-1]


def test_bands():
    assert [risk_label(s) for s in (0.49, 0.5, 0.79, 0.8)] == ["LOW", "MEDIUM", "MEDIUM", "HIGH"]


def test_high_risk_alone_does_not_escalate():
    fresh = assess(ago(0), 5, 12.0, 0.76, NOW)  # a new pothole ticket: past cases were very late
    assert fresh.label == "HIGH" and not fresh.should_escalate
    assert assess(ago(3.75), 5, 12.0, 0.76, NOW).should_escalate
    assert not assess(ago(3.7), 5, 12.0, 0.76, NOW).should_escalate


# --- escalation --------------------------------------------------------------------------------------------------

@pytest.fixture
def water(file_ticket, db, webhook):
    """Files a C005 ticket (2-day SLA) and moves it into the past. All older test tickets are finished first."""
    db.execute(text("UPDATE tickets SET status = 'CLOSED'"))
    db.commit()

    def _file(hours: float, intake=None, classification=None):
        t = file_ticket(intake or draft(taluka="Loha", locality="Loha Town", affected_scope="individual"), classification or category("C005"))
        age(db, t.id, hours)
        webhook.sent.clear()
        return t

    return _file


def age(db, ticket_id, hours):
    db.execute(text("UPDATE tickets SET created_at = created_at - make_interval(hours => :h), due_at = due_at - make_interval(hours => :h) "
                    "WHERE ticket_id = :t"), {"h": hours, "t": ticket_id})
    db.commit()


def escalated_messages(p):
    return [n for n in p["notifications"] if n["template_id"] == "TICKET_ESCALATED" and n["channel"] == "app"]


def test_acceptance_water_ticket_escalates_once(water, webhook, db):
    t = water(40)
    assert run_predictor()["escalated"] == [t.id]
    p = t.packet()
    assert p["sla"]["escalation_level"] == 1 and p["sla"]["risk_score"] >= 0.8 and p["sla"]["risk_label"] == "HIGH"
    assert p["status"] == "ASSIGNED"  # a level, not a status
    [(url, payload)] = webhook.sent
    assert url.endswith("/mock/D002") and payload["event"] == "escalation.raised" and payload["level"] == 1
    assert "summary" not in payload and "callback_url" not in payload
    assert len(escalated_messages(p)) == 1
    row = next(a for a in p["audit"] if a["action"] == "escalated_level_1")
    assert (row["actor_type"], row["step"], row["rule_id"]) == ("SCHEDULER", "sla", "SLA_RISK_HIGH")
    assert "83%" in row["reason"] and "demo history" in row["reason"]

    assert run_predictor()["escalated"] == [] and len(webhook.sent) == 1
    assert db.query(Escalation).filter_by(ticket_id=t.id).count() == 1


def test_level_two_after_the_deadline_also_alerts_the_coordination_cell(water, webhook, db):
    t = water(40)
    run_predictor()
    age(db, t.id, 10)
    assert run_predictor()["escalated"] == [t.id]
    assert [p["department_id"] for _, p in webhook.sent] == ["D002", "D002", "D020"]
    assert t.packet()["sla"]["escalation_level"] == 2 and len(escalated_messages(t.packet())) == 1
    age(db, t.id, 100)
    assert run_predictor()["escalated"] == []


def test_new_ticket_is_scored_but_not_escalated(water, webhook):
    t = water(0)
    assert run_predictor()["escalated"] == []
    assert t.packet()["sla"]["risk_score"] is not None and webhook.sent == []


def test_finished_or_proposed_tickets_are_left_alone(water):
    t = water(40)
    t.department_completes()
    assert run_predictor()["evaluated"] == 0
    assert t.act("escalate", note="x").status_code == 409


def test_sensitive_ticket_is_raised_inside_the_system_only(water, webhook, db):
    t = water(23, draft(**CHILD), category("C018", 0.96))
    assert run_predictor()["escalated"] == [t.id]
    age(db, t.id, 5)
    run_predictor()
    p = t.packet()
    assert p["sla"]["escalation_level"] == 2 and webhook.sent == [] and p["status"] == "UNDER_REVIEW"
    assert len(escalated_messages(p)) == 1


def test_ticket_waiting_for_an_officer_does_not_alert_the_department(water, webhook):
    t = water(40, None, category("C005", 0.5))
    run_predictor()
    assert t.packet()["sla"]["escalation_level"] == 1 and webhook.sent == []


def test_failed_webhook_keeps_the_alert(water, webhook):
    t = water(40)
    webhook.code = 500
    assert run_predictor()["escalated"] == [t.id]
    p = t.packet()
    assert p["sla"]["escalation_level"] == 1 and "fire_webhook:failed" in [a["action"] for a in p["audit"]]


def test_parallel_runs_escalate_once(water, db):
    t = water(40)
    scheduler = registry.Actor("SCHEDULER", "x")
    first = registry.raise_escalation(t.id, "sla_risk", 0.9, "r", scheduler, from_level=0)
    second = registry.raise_escalation(t.id, "sla_risk", 0.9, "r", registry.Actor("SCHEDULER", "y"), from_level=0)
    assert first["level"] == 1 and second == {"skipped": True}


def test_officer_can_escalate_with_a_reason(water, webhook):
    t = water(0)
    assert t.act("escalate").status_code == 422
    assert t.act("escalate", note="Hospital nearby. Call 9876543210.").status_code == 200
    assert webhook.sent[0][1]["reason"] == "Hospital nearby. Call [PHONE]."
    t.act("escalate", note="Still waiting.")
    assert t.act("escalate", note="Again.").status_code == 409
    p = t.packet()
    assert [(e["kind"], e["level"]) for e in p["escalations"]] == [("officer", 1), ("officer", 2)]


def test_scheduler_survives_errors(monkeypatch):
    def boom(*_):
        raise RuntimeError
    monkeypatch.setattr(sla_predictor, "run_predictor", boom)
    sla_predictor.scheduled_run()


# --- hotspots -----------------------------------------------------------------------------------------------------

def three(water, locality=("Loha Town", "Loha", "loha town"), intake=None, classification=None):
    return [water(200 - i * 80, (intake or draft(affected_scope="individual", taluka="Loha")).model_copy(update={"locality": name}), classification)
            for i, name in enumerate(locality)]


def test_hotspot_is_recorded_once_a_day(client, water, db):
    tickets = three(water)
    assert run_predictor()["new_hotspots"] == 1 and run_predictor()["new_hotspots"] == 0
    row = db.scalar(select(Escalation).where(Escalation.kind == "recurrence", Escalation.ticket_id == tickets[-1].id))
    assert "3 similar complaints" in row.reason
    [spot] = [h for h in client.get("/api/sla/board", headers=OFFICER).json()["hotspots"] if tickets[0].id in h["ticket_ids"]]
    assert spot["count"] == 3 and spot["newest_ticket_id"] == tickets[-1].id and spot["coordination_case"] is None


def test_two_complaints_or_different_places_are_no_hotspot(client, water):
    ids = {t.id for t in three(water, ("Kinwat Town", "Kinwat", "Islapur"))}
    assert not [h for h in client.get("/api/sla/board", headers=OFFICER).json()["hotspots"] if ids & set(h["ticket_ids"])]


def test_coordination_case_runs_the_normal_pipeline(client, water, webhook, db):
    tickets = three(water, ("Bhokar Town",) * 3, draft(affected_scope="individual", taluka="Bhokar"))
    before = [t.packet()["status"] for t in tickets]
    r = client.post("/api/sla/coordination-case", json={"ticket_id": tickets[0].id}, headers=OFFICER)
    assert r.status_code == 201
    case = client.get(f"/api/review/{r.json()['ticket_id']}", headers=OFFICER).json()
    assert case["category"]["id"] == "C029" and case["department"]["id"] == "D020" and case["status"] == "ASSIGNED"
    assert all(t.id in case["summary"] for t in tickets)
    classify = next(a for a in case["audit"] if a["step"] == "classify")
    assert classify["actor_type"] == "HUMAN_OFFICER" and classify["model"] is None
    assert [t.packet()["status"] for t in tickets] == before
    again = client.post("/api/sla/coordination-case", json={"ticket_id": tickets[1].id}, headers=OFFICER)
    assert again.status_code == 409 and case["ticket_id"] in again.json()["error"]["message"]


def test_no_shared_case_for_sensitive_or_single_complaints(client, water):
    tickets = three(water, ("Mahur Town",) * 3, draft(**CHILD | {"taluka": "Mahur"}), category("C018", 0.96))
    post = lambda i: client.post("/api/sla/coordination-case", json={"ticket_id": i}, headers=OFFICER)  # noqa: E731
    assert post(tickets[0].id).status_code == 409 and "one by one" in post(tickets[0].id).json()["error"]["message"]
    assert post(water(0).id).status_code == 409


# --- board ----------------------------------------------------------------------------------------------------------

def test_board(client, water):
    late, fresh = water(40), water(0, draft(taluka="Umri", locality="Umri Town", affected_scope="individual"), category("C013"))
    run_predictor()
    b = client.get("/api/sla/board", headers=OFFICER).json()
    assert [t["ticket_id"] for t in b["tickets"]] == [late.id, fresh.id]
    assert b["tickets"][0]["escalation_level"] == 1 and 0.8 < b["tickets"][0]["sla_used"] < 0.9
    water_department = next(d for d in b["departments"] if d["department"] == "Water Supply Department")
    assert water_department == {"department": "Water Supply Department", "open": 1, "high_risk": 1, "overdue": 0, "waiting_for_officer": 0,
                                "load": 1.0}
    assert len(b["slowest_categories"]) == 5 and b["escalates_at"] == {"risk_score": 0.8, "sla_used": settings.SLA_ESCALATE_MIN_ELAPSED}


def test_board_and_run_need_the_officer_token(client, water):
    t = water(40)
    assert client.get("/api/sla/board").status_code == 401 and client.post("/api/sla/run").status_code == 401
    assert client.post("/api/sla/run", headers=OFFICER).json()["escalated"] == [t.id]


def test_scheduler_never_changes_a_status(db):
    rows = db.scalars(select(AuditLog).where(AuditLog.actor_type == "SCHEDULER"))
    assert all("status" not in r.action for r in rows)
    assert db.scalar(select(Ticket).limit(1)) is not None
