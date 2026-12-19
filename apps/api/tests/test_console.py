"""Audit log page, protected contacts and the details in the officer's packet (spec 8.8, 11.4, 11.5, 12.2)."""
from __future__ import annotations

from app.agents.schemas import CategoryAlternative
from app.config import settings
from tests.test_graph import CHILD, OFFICER, category, draft

REVIEWER = {"Authorization": f"Bearer {settings.SENSITIVE_REVIEWER_TOKEN}"}


def test_only_a_sensitive_reviewer_reveals_contacts_and_it_is_logged(client, file_ticket, monkeypatch):
    t = file_ticket(draft(**CHILD), category("C018", 0.96))
    url = f"/api/review/{t.id}/reveal-contact"
    assert client.post(url).status_code == 401 and client.post(url, headers=OFFICER).status_code == 403
    assert t.packet()["can_reveal_contact"] is False
    p = client.get(f"/api/review/{t.id}", headers=REVIEWER).json()
    assert p["can_reveal_contact"] is True and "9876543210" not in str(p)
    assert client.post(url, headers=REVIEWER).json() == {"display_name": "Ramesh", "phone": "9876543210", "email": None}
    row = t.packet()["audit"][-1]
    assert (row["actor_id"], row["action"]) == ("sensitive_reviewer", "revealed_contact") and "9876543210" not in str(row)
    monkeypatch.setattr(settings, "SENSITIVE_REVIEWER_TOKEN", "")
    assert client.post(url, headers=REVIEWER).status_code == 401
    assert client.post(url, headers={"Authorization": "Bearer "}).status_code == 401


def test_reviewer_can_work_as_an_officer(client, file_ticket):
    t = file_ticket(draft(), category("C001", 0.5))
    r = client.post(f"/api/review/{t.id}/action", json={"action": "add_note", "note": "ok"}, headers=REVIEWER)
    assert r.status_code == 200 and t.packet()["audit"][-1]["actor_id"] == "sensitive_reviewer"


def test_packet_explains_category_and_priority(file_ticket):
    t = file_ticket(draft(), category("C001", 0.9, CategoryAlternative(category_id="C002", confidence=0.3)))
    p = t.packet()
    assert p["classification"] == {
        "rationale": "Matches the subcategory.", "model": "fake-model", "by": "AI_SYSTEM",
        "alternatives": [{"category_id": "C002", "confidence": 0.3, "subcategory": "Footpath / sidewalk damage"}],
        "nearest_departments": [],
    }
    assert p["priority_terms"] == {"severity": 30, "urgency": 12, "scope": 3, "people_reporting": 3.0}
    assert sum(p["priority_terms"].values()) == p["priority_score"]


def test_audit_log_filters(client, file_ticket, webhook):
    webhook.code = 500
    t = file_ticket(draft(), category("C001"))
    get = lambda **params: client.get("/api/audit", params=params, headers=OFFICER)  # noqa: E731
    rows = get(limit=500).json()
    assert [r["audit_id"] for r in rows] == sorted((r["audit_id"] for r in rows), reverse=True)
    assert {r["ticket_id"] for r in get(ticket_id=t.id).json()} == {t.id}
    assert {r["actor_type"] for r in get(actor_type="CITIZEN").json()} == {"CITIZEN"}
    assert "fire_webhook:failed" in [r["action"] for r in get(ticket_id=t.id, problems=True).json()]
    assert len(get(limit=3).json()) == 3
    assert get(limit=0).status_code == 422 and get(actor_type="X").status_code == 422
    assert client.get("/api/audit").status_code == 401
