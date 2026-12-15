"""Disputing a resolution (spec 8.2, 8.4 R6, 8.5, 9.2)."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.agents import graph
from app.db.models import Dispute, Ticket
from tests.test_graph import CHILD, category, draft

ROUTINE = dict(urgency="low", affected_scope="individual")


@pytest.fixture
def proposed(file_ticket):
    """A routine ticket whose resolution waits for the citizen."""

    def _make(intake=None, classification=None):
        t = file_ticket(intake or draft(**ROUTINE), classification or category("C009"))
        t.department_completes()
        assert t.packet()["status"] == "RESOLVED_PENDING_CONFIRMATION"
        return t

    return _make


def test_dispute_returns_to_the_queue_with_r6(proposed, webhook, db):
    t = proposed()
    before = t.packet()
    sent = len(webhook.sent)
    assert t.dispute("The lamp is still dark. Call 9876543210, Ramesh.").json()["status"] == "REOPENED"
    p = t.packet()
    assert p["status"] == "UNDER_REVIEW" and p["route"] == "human" and p["gate_rule_ids"] == ["R6_DISPUTE_REOPENED"]
    assert (before["priority_label"], p["priority_label"]) == ("MEDIUM", "HIGH")
    assert p["category"] == before["category"] and p["department"] == before["department"] and p["assignee"] is None
    assert len(webhook.sent) == sent  # nothing goes out until an officer acts
    assert p["disputes"][0]["reason"] == "The lamp is still dark. Call [PHONE], [NAME]."
    assert p["resolution_text"]  # the officer sees which fix was disputed
    assert db.scalar(select(Dispute).where(Dispute.ticket_id == t.id)).reason_text.startswith("The lamp")
    assert [h["to_status"] for h in p["status_history"]][-2:] == ["REOPENED", "UNDER_REVIEW"]
    steps = [a["step"] for a in p["audit"]][len(before["audit"]):]
    assert steps[:2] == ["tool:update_status", "citizen:dispute"]
    assert {"policy_gate", "case_memory", "dedup", "decide"} <= set(steps) and "classify" not in steps
    assert "9876543210" not in str(p["audit"]) and "Ramesh" not in str(p["audit"])
    assert p["notifications"][-1]["template_id"] == "TICKET_REOPENED"
    assert ("dispute", 0) in [(e["kind"], e["level"]) for e in p["escalations"]]


def test_full_loop_until_the_citizen_is_satisfied(proposed, webhook):
    t = proposed()
    t.dispute()
    assert t.act("approve_assignment").json()["status"] == "ASSIGNED"
    assert webhook.sent[-1][1]["requested_by"] == "HUMAN_OFFICER"
    # After a dispute the AI may no longer propose a resolution by itself.
    assert t.department_completes().json()["status"] == "ASSIGNED"
    t.act("resolve", resolution_text="New lamp fitted.")
    t.dispute()
    p = t.packet()
    assert p["priority_label"] == "CRITICAL" and len(p["disputes"]) == 2
    t.act("resolve", resolution_text="Cable replaced.")
    assert t.confirm().json()["status"] == "CLOSED"
    assert t.dispute().status_code == 409


def test_only_a_proposed_resolution_of_ones_own_can_be_disputed(client, proposed, file_ticket, db):
    open_ticket = file_ticket(draft(), category("C001"))
    assert open_ticket.dispute().status_code == 409
    t = proposed()
    r = client.post(f"/api/grievances/{t.id}/dispute", json={"reason_text": "still broken"}, headers=open_ticket.headers)
    assert r.status_code == 404
    assert t.dispute("  ").status_code == 422
    assert t.packet()["status"] == "RESOLVED_PENDING_CONFIRMATION" and db.get(Ticket, t.id).dispute_count == 0


def test_sensitive_ticket_keeps_its_rules(file_ticket):
    t = file_ticket(draft(**CHILD), category("C018", 0.96))
    t.act("approve_assignment"), t.act("resolve", resolution_text="Checked.")
    t.dispute("He still works there.")
    p = t.packet()
    assert p["gate_rule_ids"] == ["R1_SENSITIVE", "R2_IDENTITY_HIDING", "R3_AUTO_NOT_ALLOWED", "R5_RISK_SIGNAL", "R6_DISPUTE_REOPENED"]
    assert p["identity_protected"] and {n["channel"] for n in p["notifications"]} == {"app"}


def test_officer_choices_survive_a_dispute(file_ticket):
    t = file_ticket(draft(**ROUTINE), category("C009", 0.5))
    t.act("override_department", department_id="D008"), t.act("set_priority", priority="LOW")
    t.act("approve_assignment"), t.act("resolve", resolution_text="Done.")
    t.dispute()
    p = t.packet()
    assert p["department"]["id"] == "D008" and p["priority_label"] == "MEDIUM"  # LOW, one level up


def test_incident_membership_is_kept(proposed, file_ticket):
    a = proposed(draft(), category("C001"))
    b = file_ticket(draft(), category("C001"))
    incident = a.packet()["incident"]
    a.dispute()
    assert a.packet()["incident"] == incident and incident["count"] == 2 and b.packet()["incident"]["count"] == 2


def test_crash_leaves_the_ticket_visible_and_usable(proposed, monkeypatch):
    class Broken:
        def invoke(self, _):
            raise RuntimeError
    monkeypatch.setattr(graph, "DISPUTE_GRAPH", Broken())
    t = proposed()
    with pytest.raises(RuntimeError):
        t.dispute()
    assert t.packet()["status"] == "REOPENED"
    assert t.act("override_department", department_id="D005").json()["status"] == "UNDER_REVIEW"
