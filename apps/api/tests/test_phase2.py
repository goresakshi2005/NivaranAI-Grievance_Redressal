"""Phase 2, milestone N2: computed confidence, duplicate window by category, department load in SLA risk, the
out-of-scope flag, reported-again detection and request limits (docs/FEATURE_PLAN.md)."""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import select

from app.agents.nodes.classify import calibrate, neighbour_share
from app.agents.schemas import CategoryAlternative, Classification
from app.config import settings
from app.db.models import AuditLog, CategoryStats, Insight
from app.services import duplicates, ratelimit
from app.services.embeddings import embed_text
from app.services.sla_predictor import assess, department_load
from tests.test_dedup import leak
from tests.test_graph import category, draft


def answer(confidence=0.95, *alternatives) -> Classification:
    return Classification(category_id="C001", confidence=confidence, rationale="r",
                          alternatives=[CategoryAlternative(category_id=i, confidence=c) for i, c in alternatives])


# --- computed confidence -----------------------------------------------------------------------------------------

@pytest.fixture
def neighbours_count(monkeypatch):
    """The other test files run with this signal off (tests/conftest.py). Here it has its real weight."""
    monkeypatch.setattr(settings, "CONFIDENCE_W_NEIGHBOURS", 0.35)


def test_agreeing_signals_keep_the_models_number(neighbours_count):
    confidence, signals = calibrate(answer(0.95, ("C002", 0.2)), 0.95, 1.0, 0)
    assert confidence == 0.95
    assert signals == {"model": 0.95, "margin": 1.0, "neighbours": 1.0, "complete": 1.0, "combined": 0.98}


def test_disagreeing_past_cases_pull_confidence_below_the_gate(neighbours_count):
    confidence, signals = calibrate(answer(0.95), 0.95, 0.4, 0)
    assert confidence == signals["combined"] == 0.77 < settings.GATE_CONFIDENCE_THRESHOLD
    assert calibrate(answer(0.95), 0.95, 0.6, 0)[0] >= settings.GATE_CONFIDENCE_THRESHOLD  # three of five agree: enough


@pytest.mark.parametrize("neighbours", [0.0, 0.2, 0.4, 0.6, 0.8, 1.0, None])
@pytest.mark.parametrize("model", [0.3, 0.75, 0.95, 1.0])
def test_confidence_is_never_raised(model, neighbours, neighbours_count):
    checked = answer(model)
    assert calibrate(checked, model, neighbours, 0)[0] <= checked.confidence


def test_missing_details_and_a_small_lead_lower_it(neighbours_count):
    full = calibrate(answer(0.9), 0.9, 0.6, 0)[0]
    assert calibrate(answer(0.9), 0.9, 0.6, 2)[0] < full
    assert calibrate(answer(0.9, ("C002", 0.7)), 0.9, 0.6, 0)[0] < full


def test_without_history_the_other_signals_decide():
    confidence, signals = calibrate(answer(0.9), 0.9, None, 0)
    assert signals["neighbours"] is None and confidence == 0.9


def test_past_cases_vote(client):
    pothole = embed_text("There is a large pothole on the main road and vehicles are getting damaged.")
    assert neighbour_share(pothole, "C001") >= 0.8
    assert neighbour_share(pothole, "C013") == 0.0


def test_a_category_the_past_cases_support_stays_automatic(file_ticket, neighbours_count):
    p = file_ticket(draft(), category("C001")).packet()
    assert p["route"] == "auto" and p["confidence"] == 0.93
    assert p["confidence_signals"]["neighbours"] >= 0.8 and p["confidence_signals"]["model"] == 0.93


def test_a_category_the_past_cases_contradict_goes_to_an_officer(file_ticket, neighbours_count, db):
    """The model is sure (0.95) that a pothole is a certificate delay. Nothing similar was ever filed there."""
    t = file_ticket(draft(), category("C013", 0.95))
    p = t.packet()
    assert p["confidence_signals"]["neighbours"] == 0.0 and p["confidence"] < settings.GATE_CONFIDENCE_THRESHOLD
    assert p["route"] == "human" and "R4_LOW_CONFIDENCE" in p["gate_rule_ids"] and p["status"] == "UNDER_REVIEW"
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.step == "classify"))
    assert row.output["model_confidence"] == 0.95 and row.output["signals"]["combined"] == float(row.confidence)


# --- outside this office's scope ---------------------------------------------------------------------------------

def test_no_fitting_category_is_flagged_for_the_officer_and_the_citizen(file_ticket):
    nothing = Classification(category_id=None, confidence=0.0, rationale="No category covers a bank dispute.", alternatives=[])
    t = file_ticket(draft(description_en="My bank deducted money twice.", description_redacted="My bank deducted money twice."), nothing)
    p = t.packet()
    assert p["out_of_scope_suspected"] is True and p["route"] == "human" and p["status"] == "UNDER_REVIEW"
    assert p["gate_rule_ids"] == ["R0_NO_CATEGORY"]  # still a human's decision: the AI never rejects
    hints = p["classification"]["nearest_departments"]
    assert len(hints) == 3 and all(set(h) == {"department_id", "department", "similarity"} for h in hints)
    assert t.seen_by_citizen()["out_of_scope_suspected"] is True


def test_an_ai_failure_is_not_called_out_of_scope(file_ticket):
    t = file_ticket(draft())  # no classification reply: the AI was down
    assert t.packet()["out_of_scope_suspected"] is False and t.seen_by_citizen()["out_of_scope_suspected"] is False


def test_a_classified_ticket_is_not_flagged(file_ticket):
    assert file_ticket(draft(), category("C001")).packet()["out_of_scope_suspected"] is False


# --- duplicate window ---------------------------------------------------------------------------------------------

def test_window_follows_the_categorys_usual_time_to_fix(client, db, monkeypatch):
    stats = {s.category_id: float(s.median_days) for s in db.scalars(select(CategoryStats))}
    slow, fast = max(stats, key=stats.get), min(stats, key=stats.get)
    assert duplicates.window_for(db, slow) > duplicates.window_for(db, fast)
    assert duplicates.window_for(db, slow) == dt.timedelta(hours=stats[slow] * 24)
    monkeypatch.setattr(settings, "DEDUP_WINDOW_MAX_HOURS", 100)
    monkeypatch.setattr(settings, "DEDUP_WINDOW_MIN_HOURS", 90)
    assert duplicates.window_for(db, slow) == dt.timedelta(hours=100) and duplicates.window_for(db, fast) == dt.timedelta(hours=90)


def test_window_without_a_category_or_history_is_the_default(client, db):
    default = dt.timedelta(hours=settings.DEDUP_WINDOW_HOURS)
    assert duplicates.window_for(db, None) == default and duplicates.window_for(db, "C999") == default


# --- reported again after closing ---------------------------------------------------------------------------------

def test_a_problem_reported_again_after_closing_is_pointed_out(file_ticket, db):
    first = file_ticket(leak(0), category("C003"))
    assert first.department_completes().status_code == 200 and first.confirm().status_code == 200
    assert first.packet()["status"] == "CLOSED"
    again = file_ticket(leak(1), category("C003"))
    p = again.packet()
    assert p["repeat_of"] == first.id
    assert p["incident"]["count"] == 1  # a closed ticket is never pulled into a new group
    assert p["priority_label"] == first.packet()["priority_label"]  # information only: priority is unchanged
    note = db.scalar(select(Insight).where(Insight.kind == "repeat_failure").order_by(Insight.id.desc()))
    assert note.scope["ticket_ids"] == [first.id, again.id] and first.id in note.body
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == again.id, AuditLog.step == "dedup"))
    assert row.output["repeat_of"] == first.id and "closed recently" in row.reason


def test_a_different_problem_in_the_same_place_is_not_a_repeat(file_ticket):
    first = file_ticket(leak(0), category("C003"))
    first.department_completes(), first.confirm()
    other = file_ticket(draft(locality="Vazirabad", taluka="Nanded"), category("C001"))
    assert other.packet()["repeat_of"] is None


# --- department load in SLA risk ----------------------------------------------------------------------------------

NOW = dt.datetime(2026, 12, 19, tzinfo=dt.UTC)


def risk(load: float) -> float:
    return assess(NOW - dt.timedelta(days=1), 4, 2.0, 0.2, NOW, load).score


def test_only_an_overloaded_department_adds_risk():
    assert risk(0.5) == risk(1.0) == assess(NOW - dt.timedelta(days=1), 4, 2.0, 0.2, NOW).score
    assert risk(1.5) == pytest.approx(risk(1.0) + settings.SLA_BACKLOG_WEIGHT / 2)
    assert risk(2.0) == risk(9.0) == pytest.approx(risk(1.0) + settings.SLA_BACKLOG_WEIGHT)  # capped


def test_load_compares_departments_with_each_other():
    class T:
        def __init__(self, d):
            self.department_id = d

    assert department_load([T("D1"), T("D1"), T("D1"), T("D2")]) == {"D1": 1.5, "D2": 0.5}
    assert department_load([T("D1")]) == {"D1": 1.0} and department_load([]) == {}


# --- request limits -----------------------------------------------------------------------------------------------

def test_limit_counts_within_its_window_only():
    assert [ratelimit.allow("k", 2, 60, now=t) for t in (0, 1, 2, 59)] == [True, True, False, False]
    assert ratelimit.allow("k", 2, 60, now=60.5) is True  # the first call has left the window
    assert all(ratelimit.allow("off", 0, 60, now=0) for _ in range(50))  # 0 switches a limit off


def test_too_many_new_citizens_from_one_address_are_refused(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_CITIZENS_PER_HOUR", 2)
    codes = [client.post("/api/citizens", json={"preferred_language": "en"}).status_code for _ in range(3)]
    assert codes == [201, 201, 429]


def test_too_many_messages_are_refused_before_any_ai_call(client, fake_llm, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_MESSAGES_PER_MINUTE", 1)
    calls = fake_llm(draft())
    headers = {"X-Citizen-Id": client.post("/api/citizens", json={"preferred_language": "en"}).json()["citizen_id"]}
    session = client.post("/api/intake/sessions", json={"language": "en"}, headers=headers).json()["session_id"]
    assert client.post(f"/api/intake/{session}/message", json={"text": "There is a pothole."}, headers=headers).status_code == 200
    refused = client.post(f"/api/intake/{session}/message", json={"text": "And another."}, headers=headers)
    assert refused.status_code == 429 and refused.headers["Retry-After"] == "60" and len(calls) == 1
