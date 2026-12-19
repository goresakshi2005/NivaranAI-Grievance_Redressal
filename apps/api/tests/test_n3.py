"""Phase 2, milestone N3: pipeline progress for the citizen and the officer, confirmation reminders, and closing a
resolution nobody answered (docs/DECISIONS.md #110 to #112)."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import select, text

from app.db.models import AuditLog, Ticket
from app.services.sla_predictor import run_predictor
from tests.test_graph import CHILD, category, draft

STEPS = ["understand", "policy", "recall", "duplicates", "act"]


def progress(client, t) -> dict:
    return client.get(f"/api/grievances/{t.id}/progress", headers=t.headers).json()


# --- progress ----------------------------------------------------------------------------------------------------

def test_routine_ticket_shows_five_finished_steps_with_facts(client, file_ticket):
    t = file_ticket(draft(), category("C001"))
    p = progress(client, t)
    assert [s["key"] for s in p["steps"]] == STEPS and {s["state"] for s in p["steps"]} == {"done"}
    assert p["finished"] and not p["restricted"] and p["entry"] == "new"
    by = {s["key"]: s for s in p["steps"]}
    assert by["policy"]["rules"] == ["R_AUTO_OK"] and by["policy"]["facts"] == {"route": "auto"}
    assert by["understand"]["facts"]["category"] and by["act"]["facts"]["department"]
    assert all("reason" not in s for s in p["steps"])  # the reasoning text is for officers


def test_sensitive_ticket_shows_states_only(client, file_ticket):
    t = file_ticket(draft(**CHILD), category("C018"))
    p = progress(client, t)
    assert p["restricted"] and p["finished"]
    assert all(set(s) == {"key", "state"} for s in p["steps"]) and [s["key"] for s in p["steps"]] == STEPS
    full = t.packet()["progress"]  # the officer sees the reasons
    assert not full["restricted"] and all(s["reason"] for s in full["steps"] if s["state"] == "done")


def test_unclassified_ticket_shows_states_only(client, file_ticket):
    t = file_ticket(draft(), category(None))
    assert all(set(s) == {"key", "state"} for s in progress(client, t)["steps"])


def test_progress_while_the_pipeline_runs(client, file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    # As it looked after the second step: later rows removed, ticket still SUBMITTED.
    first = db.scalar(select(AuditLog.audit_id).where(AuditLog.ticket_id == t.id, AuditLog.step == "case_memory"))
    db.execute(text("DELETE FROM audit_log WHERE ticket_id = :t AND audit_id >= :a"), {"t": t.id, "a": first})
    db.execute(text("UPDATE tickets SET status = 'SUBMITTED' WHERE ticket_id = :t"), {"t": t.id})
    db.commit()
    p = progress(client, t)
    assert [s["state"] for s in p["steps"]] == ["done", "done", "running", "waiting", "waiting"] and not p["finished"]


def test_last_step_is_running_until_its_own_row_exists(client, file_ticket, db):
    """On the automatic lane the status is already ASSIGNED while the last step is still sending the work order."""
    t = file_ticket(draft(), category("C001"))
    db.execute(text("DELETE FROM audit_log WHERE ticket_id = :t AND step = 'decide'"), {"t": t.id})
    db.commit()
    p = progress(client, t)
    assert t.packet()["status"] == "ASSIGNED" and not p["finished"]
    assert [s["state"] for s in p["steps"]] == ["done", "done", "done", "done", "running"]


def test_officer_taking_over_a_crashed_run_ends_it(client, file_ticket, db):
    t = file_ticket(draft(), category("C001"))
    db.execute(text("DELETE FROM audit_log WHERE ticket_id = :t AND step IN ('dedup', 'decide')"), {"t": t.id})
    db.commit()
    assert t.act("add_note", note="Checked by hand.").status_code == 200
    p = progress(client, t)
    assert p["finished"] and [s["state"] for s in p["steps"]] == ["done", "done", "done", "skipped", "skipped"]


def test_dispute_run_has_no_understand_step(client, file_ticket):
    t = file_ticket(draft(), category("C001"))
    t.department_completes()
    assert t.dispute().status_code == 200
    p = progress(client, t)
    assert p["entry"] == "dispute" and [s["key"] for s in p["steps"]] == STEPS[1:] and p["finished"]


def test_progress_is_only_for_the_owner(client, file_ticket):
    t = file_ticket(draft(), category("C001"))
    other = {"X-Citizen-Id": client.post("/api/citizens", json={}).json()["citizen_id"]}
    assert client.get(f"/api/grievances/{t.id}/progress", headers=other).status_code == 404


# --- reminders ---------------------------------------------------------------------------------------------------

def resolved(file_ticket, db, days_ago: float):
    t = file_ticket(draft(), category("C001"))
    t.department_completes()
    db.execute(text("UPDATE tickets SET resolved_at = now() - make_interval(hours => :h) WHERE ticket_id = :t"),
               {"h": int(days_ago * 24), "t": t.id})
    db.commit()
    return t


def reminders(t) -> list[dict]:
    return [n for n in t.packet()["notifications"] if n["template_id"] == "CONFIRM_REMINDER" and n["channel"] == "app"]


def test_one_reminder_after_the_waiting_time(file_ticket, db):
    t = resolved(file_ticket, db, 3.5)
    assert t.id in run_predictor()["reminded"] and t.id not in run_predictor()["reminded"]
    assert len(reminders(t)) == 1 and t.id in reminders(t)[0]["message"]
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == t.id, AuditLog.action == "confirm_reminder"))
    assert row.actor_type == "SCHEDULER" and row.output["template_id"] == "CONFIRM_REMINDER"
    assert t.packet()["status"] == "RESOLVED_PENDING_CONFIRMATION"  # reminded, never closed


def test_no_reminder_too_early_or_after_an_answer(file_ticket, db):
    early = resolved(file_ticket, db, 1)
    answered = resolved(file_ticket, db, 5)
    answered.confirm()
    reminded = run_predictor()["reminded"]
    assert early.id not in reminded and answered.id not in reminded


def test_officer_closes_only_after_reminder_and_twice_the_time(client, file_ticket, db):
    t = resolved(file_ticket, db, 3.5)
    run_predictor()
    assert not t.packet()["can_close_unconfirmed"]
    assert t.act("close_unconfirmed", note="No answer from the citizen.").status_code == 409  # too early

    db.execute(text("UPDATE tickets SET resolved_at = now() - interval '7 days' WHERE ticket_id = :t"), {"t": t.id})
    db.commit()
    from tests.test_graph import OFFICER
    waiting = client.get("/api/sla/board", headers=OFFICER).json()["awaiting_confirmation"]
    assert [w["ticket_id"] for w in waiting if w["ticket_id"] == t.id] == [t.id]
    assert t.packet()["can_close_unconfirmed"]
    assert t.act("close_unconfirmed").status_code == 422  # a note is required
    assert t.act("close_unconfirmed", note="No answer from the citizen.").json()["status"] == "CLOSED"
    seen = t.seen_by_citizen()
    assert seen["status_history"][-1] == seen["status_history"][-1] | {"status": "CLOSED", "actor_type": "HUMAN_OFFICER"}
    assert any("did not hear back" in n["message"] for n in seen["notifications"])


def test_without_a_reminder_the_officer_cannot_close(file_ticket, db):
    t = resolved(file_ticket, db, 10)  # long ago, but the scheduler has not run
    assert t.act("close_unconfirmed", note="No answer.").status_code == 409


def test_scheduler_itself_closes_nothing(file_ticket, db):
    t = resolved(file_ticket, db, 30)
    run_predictor()
    run_predictor()
    assert db.scalar(select(Ticket.status).where(Ticket.ticket_id == t.id)) == "RESOLVED_PENDING_CONFIRMATION"
