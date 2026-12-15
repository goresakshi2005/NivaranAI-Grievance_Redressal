"""Demo data, demo-only controls and the files that judges read (spec 16, 18 M10, 20)."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select, text

from app.config import Settings, settings
from app.db.models import AuditLog, Ticket
from app.seed import demo_tickets
from app.seed.demo_tickets import Demo, DemoError, load_inputs, seed
from tests.conftest import REPO_ROOT
from tests.test_graph import OFFICER, category, draft


def test_demo_data_works_even_with_the_ai_off(client, db):
    """The venue's network may fail: everything then goes through an officer, and the set is still complete."""
    db.execute(text("UPDATE tickets SET created_at = created_at - interval '30 days'"))
    db.commit()
    done = seed(Demo(client, settings.OFFICER_API_TOKEN))
    assert list(done) == [i["key"] for i in load_inputs()]
    status = lambda key: db.get(Ticket, done[key]).status  # noqa: E731
    assert status("closed-1") == status("closed-2") == "CLOSED"
    assert status("disputed") == "UNDER_REVIEW" and db.get(Ticket, done["disputed"]).dispute_count == 1
    assert status("SLA") == "ASSIGNED" and status("B") == "UNDER_REVIEW"
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == done["SLA"], AuditLog.action == "demo_backdate"))
    assert row.output == {"hours": 40}


def test_demo_inputs_cover_the_scenarios():
    items = load_inputs()
    assert [i["key"] for i in items][:6] == ["A", "B", "C1", "C2", "C3", "SLA"] and len(items) == 16
    assert {i["language"] for i in items} == {"mr", "hi", "en"} and len({i["key"] for i in items}) == 16


def test_clarifying_questions_are_answered(client, fake_llm):
    ask = draft(missing_fields=["location"], clarifying_question="Where?")
    fake_llm(ask, draft(), category("C001"))
    ticket = Demo(client, settings.OFFICER_API_TOKEN).file("pothole", answers=["In Thara."])
    assert ticket.packet()["status"] == "ASSIGNED"
    fake_llm(*[draft(missing_fields=["description"], clarifying_question="What?")] * 6)
    with pytest.raises(DemoError, match="keeps asking"):
        Demo(client, settings.OFFICER_API_TOKEN).file("asdfgh")


def test_seed_endpoint_runs_once(client, monkeypatch):
    runs = []
    monkeypatch.setattr(demo_tickets, "seed_in_background", lambda: runs.append(1))
    assert client.post("/api/admin/seed/demo").status_code == 401
    assert client.post("/api/admin/seed/demo", headers=OFFICER).json() == {"started": True, "complaints": 16}
    assert client.post("/api/admin/seed/demo", headers=OFFICER).status_code == 409 and runs == [1]


def test_backdate_is_demo_only_and_limited(client, file_ticket, monkeypatch):
    t = file_ticket(draft(), category("C001"))
    post = lambda **body: client.post("/api/admin/simulate/backdate", json={"ticket_id": t.id, **body}, headers=OFFICER)  # noqa: E731
    assert post(hours=-5).status_code == 422 and post(hours=10).status_code == 200
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    assert post(hours=10).status_code == 404


@pytest.mark.parametrize(("value", "expected"), [("# a comment", ""), ("  # a comment", ""), ("", ""), (" secret ", "secret")])
def test_a_comment_is_never_a_token(value, expected):
    s = Settings(_env_file=None, OFFICER_API_TOKEN=value, SENSITIVE_REVIEWER_TOKEN=value)
    assert (s.OFFICER_API_TOKEN, s.SENSITIVE_REVIEWER_TOKEN) == (expected, expected)


def test_example_env_has_no_comment_after_an_empty_value():
    """Docker Compose would read the comment as the value."""
    lines = (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert [x for x in lines if "=" in x and not x.startswith("#") and x.split("=", 1)[1].strip().startswith("#")] == []


def test_exported_api_reference_is_current(client):
    """If this fails run scripts/export_openapi.py."""
    from app.main import app
    saved = json.loads((REPO_ROOT / "docs" / "openapi.json").read_text(encoding="utf-8"))
    assert saved == json.loads(json.dumps(app.openapi()))
