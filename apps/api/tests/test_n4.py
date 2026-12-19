"""Phase 2, milestone N4: analytics, heat grid, overview, surge and quiet-area notes, public figures and the cost
meter (docs/DECISIONS.md #115 to #119)."""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import select, text

from app.config import settings
from app.db.models import AuditLog, History, Insight, Ticket
from app.services.aggregates import cell, public_share
from app.services.insights import binomial_cdf, find_quiet_areas, poisson_tail, run_insights
from tests.test_graph import CHILD, OFFICER, category, draft

NOW = dt.datetime.now(dt.UTC)


def count(db, where: str = "TRUE", **params) -> int:
    return db.scalar(text(f"SELECT count(*) FROM tickets WHERE {where}"), params)


@pytest.fixture
def seed(db):
    """Adds bare tickets straight into the table (no AI), and removes them afterwards."""
    made = []

    def _add(n: int, category_id: str | None, taluka: str, locality: str = "Somewhere", hours_ago: float = 1) -> None:
        for _ in range(n):
            ticket_id = f"NVR-S{len(made):05d}"
            made.append(ticket_id)
            db.add(Ticket(
                ticket_id=ticket_id, language="en", input_mode="text", raw_input="x", description_en="x", description_redacted="x",
                draft={"description_original": "x", "affected_scope": "street"}, category_id=category_id, route="human",
                gate_rule_ids=["R4_LOW_CONFIDENCE"], status="UNDER_REVIEW", priority_label="LOW", priority_score=10,
                sentiment="calm", urgency="low", taluka=taluka, locality=locality, created_at=NOW - dt.timedelta(hours=hours_ago),
            ))
        db.commit()

    db.execute(text("DELETE FROM insights"))
    db.commit()
    yield _add
    db.execute(text("DELETE FROM tickets WHERE ticket_id LIKE 'NVR-S%'"))
    db.execute(text("DELETE FROM insights"))
    db.commit()


# --- the arithmetic ----------------------------------------------------------------------------------------------

def test_poisson_and_binomial_tails():
    assert poisson_tail(0, 2.0) == 1.0 and poisson_tail(3, 0.0) == 0.0
    assert poisson_tail(1, 1.0) == pytest.approx(0.6321, abs=1e-4)  # 1 - e^-1
    assert poisson_tail(5, 0.5) == pytest.approx(0.000172, abs=1e-6)
    assert binomial_cdf(0, 10, 0.5) == pytest.approx(1 / 1024) and binomial_cdf(10, 10, 0.5) == 1.0
    assert binomial_cdf(1, 4, 0.5) == pytest.approx(5 / 16)


def test_small_counts_are_withheld():
    assert [cell(n) for n in (0, 1, 2, 3, 40)] == [0, None, None, 3, 40]
    assert public_share(5, 10) == 0.5
    assert public_share(1, 10) is None and public_share(9, 10) is None  # either part would be a small group
    assert public_share(2, 2) is None and public_share(0, 10) == 0.0


# --- analytics ---------------------------------------------------------------------------------------------------

def test_analytics_matches_direct_counts(client, file_ticket, db):
    file_ticket(draft(), category("C001"))
    file_ticket(draft(**CHILD), category("C018"))
    file_ticket(draft(), category(None))
    a = client.get("/api/analytics?days=7", headers=OFFICER).json()
    recent = "created_at >= now() - interval '7 days'"
    assert a["totals"]["received"] == count(db, recent) == sum(d["auto"] + d["human"] for d in a["volume"])
    assert a["totals"]["open"] == count(db, f"{recent} AND status NOT IN ('CLOSED', 'REJECTED')")
    assert a["totals"]["closed"] == count(db, f"{recent} AND status = 'CLOSED'")
    assert sum(c["count"] for c in a["by_category"]) == sum(d["received"] for d in a["by_department"]) == a["totals"]["received"]
    assert sum(d["auto"] for d in a["volume"]) == count(db, f"{recent} AND route = 'auto'")
    by = {c["name"]: c for c in a["by_category"]}
    assert by["Not classified"]["count"] == count(db, f"{recent} AND category_id IS NULL")
    pothole = next(c for c in a["by_category"] if c["category_id"] == "C001")
    assert pothole["count"] == count(db, f"{recent} AND category_id = 'C001'")
    for d in a["by_department"]:
        if d["department_id"]:
            assert d["received"] == count(db, f"{recent} AND department_id = :d", d=d["department_id"])
    assert a["rates"]["ai_lane_share"] == pytest.approx(count(db, f"{recent} AND route = 'auto'") / a["totals"]["received"], abs=1e-4)
    assert len(a["volume"]) in (8, 9)  # every day of the range is there, also the empty ones


def test_protected_categories_are_never_listed_by_category(client, file_ticket, db):
    file_ticket(draft(**CHILD), category("C018"))
    a = client.get("/api/analytics?days=7", headers=OFFICER).json()
    protected = set(db.scalars(text("SELECT category_id FROM categories WHERE sensitive OR identity_hiding")))
    assert not protected & {c["category_id"] for c in a["by_category"]}
    assert any(c["name"] == "Protected categories" and c["count"] >= 1 for c in a["by_category"])


def test_department_filter_and_login(client, file_ticket, db):
    file_ticket(draft(), category("C001"))
    a = client.get("/api/analytics?days=7&department_id=D001", headers=OFFICER).json()
    assert a["totals"]["received"] == count(db, "created_at >= now() - interval '7 days' AND department_id = 'D001'") >= 1
    assert [d["department_id"] for d in a["by_department"]] == ["D001"]
    for path in ("/api/analytics", "/api/analytics/heatgrid", "/api/analytics/overview", "/api/insights"):
        assert client.get(path).status_code == 401
    assert client.get("/api/analytics?days=0", headers=OFFICER).status_code == 422


def test_heat_grid_counts_open_tickets_by_place(client, seed, db):
    protected = db.scalar(text("SELECT category_id FROM categories WHERE sensitive LIMIT 1"))
    seed(4, "C003", "Mahur")
    seed(2, protected, "Mahur")
    seed(1, None, "Mahur")
    g = client.get("/api/analytics/heatgrid", headers=OFFICER).json()
    c = next(c for c in g["cells"] if c["taluka"] == "Mahur" and c["category_id"] == "C003")
    assert c["count"] == count(db, "taluka = 'Mahur' AND category_id = 'C003' AND status NOT IN ('CLOSED', 'REJECTED')") == 4
    assert not any(c["category_id"] == protected for c in g["cells"])
    assert g["left_out"]["protected"] >= 2 and g["left_out"]["no_place_or_category"] >= 1
    assert "Mahur" in g["talukas"] and g["max"] >= 4
    assert sum(c["count"] for c in g["cells"]) + sum(g["left_out"].values()) == count(db, "status NOT IN ('CLOSED', 'REJECTED')")


def test_overview_tiles_match_direct_counts(client, file_ticket, db):
    file_ticket(draft(**CHILD), category("C018"))
    o = client.get("/api/analytics/overview", headers=OFFICER).json()
    assert o["tiles"]["open"] == count(db, "status NOT IN ('CLOSED', 'REJECTED')")
    assert o["tiles"]["waiting_for_officer"] == count(db, "route = 'human' AND status IN ('SUBMITTED', 'UNDER_REVIEW', 'REOPENED')")
    assert len(o["at_risk"]) <= 5 and isinstance(o["insights"], list)


# --- surge and quiet areas ---------------------------------------------------------------------------------------

def test_a_burst_makes_exactly_one_surge_note(client, seed, db):
    seed(5, "C003", "Mahur")
    assert run_insights()["surges"] == 1 and run_insights()["surges"] == 0
    note = db.scalars(select(Insight).where(Insight.kind == "surge")).one()
    assert note.scope["category_id"] == "C003" and note.scope["taluka"] == "Mahur" and note.scope["count"] == 5
    assert note.made_by == "SCHEDULER" and "5 complaints" in note.body
    logged = db.scalar(select(AuditLog).where(AuditLog.action == "surge_detected").order_by(AuditLog.audit_id.desc()))
    assert logged.actor_type == "SCHEDULER" and logged.ticket_id is None
    assert db.scalar(text("SELECT count(*) FROM tickets WHERE ticket_id LIKE 'NVR-S%' AND status <> 'UNDER_REVIEW'")) == 0  # nothing touched


def test_no_surge_below_the_minimum_outside_the_window_or_for_protected_kinds(seed, db):
    protected = db.scalar(text("SELECT category_id FROM categories WHERE sensitive LIMIT 1"))
    seed(settings.SURGE_MIN_COUNT - 1, "C003", "Mahur")
    seed(6, "C001", "Umri", hours_ago=settings.SURGE_WINDOW_HOURS + 5)
    seed(6, protected, "Kinwat")
    assert run_insights()["surges"] == 0


def test_a_dismissed_surge_does_not_come_back(client, seed, db):
    seed(5, "C003", "Mahur")
    run_insights()
    note = client.get("/api/insights", headers=OFFICER).json()[0]
    assert client.post(f"/api/insights/{note['id']}/dismiss", headers=OFFICER).json() == {"id": note["id"], "dismissed": True}
    assert client.get("/api/insights", headers=OFFICER).json() == [] and run_insights()["surges"] == 0
    assert db.scalar(select(AuditLog.actor_type).where(AuditLog.action == "dismiss_insight").order_by(AuditLog.audit_id.desc())) == "HUMAN_OFFICER"
    assert client.post("/api/insights/999999/dismiss", headers=OFFICER).status_code == 404


def test_quiet_area_needs_enough_complaints_overall(seed, db):
    taluka, locality, seen = db.execute(text(
        "SELECT broad_location_taluka, broad_location_locality, count(*) FROM history GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 1")).one()
    db.execute(text("UPDATE tickets SET created_at = created_at - interval '90 days' WHERE ticket_id NOT LIKE 'NVR-S%'"))
    db.commit()
    seed(10, "C003", "Elsewhere")
    assert find_quiet_areas(db, dt.datetime.now(dt.UTC)) == []  # ten complaints say nothing about one locality
    total = db.scalar(select(text("count(*)")).select_from(History))
    needed = int(settings.QUIET_MIN_EXPECTED * total / seen * 1.6)
    seed(needed, "C003", "Elsewhere")
    quiet = find_quiet_areas(db, dt.datetime.now(dt.UTC))
    top = next(q for q in quiet if (q["taluka"], q["locality"]) == (taluka, locality))
    assert top["count"] == 0 and top["expected"] >= settings.QUIET_MIN_EXPECTED
    assert run_insights()["quiet_areas"] == len(quiet) and run_insights()["quiet_areas"] == 0
    assert "not proof of under-reporting" in db.scalars(select(Insight.body).where(Insight.kind == "quiet_area")).first()


# --- public ------------------------------------------------------------------------------------------------------

def test_public_figures_need_no_login_and_show_no_small_cell(client, file_ticket, seed, db):
    file_ticket(draft(**CHILD), category("C018"))
    protected = db.scalar(text("SELECT category_id FROM categories WHERE sensitive LIMIT 1"))
    seed(2, "C003", "Mahur")      # too few to show
    seed(4, "C003", "Umri")
    seed(6, protected, "Kinwat")  # many, but protected: never by place
    s = client.get("/api/public/stats").json()
    shown = {t["taluka"]: t["received"] for t in s["by_taluka"]}
    assert "Mahur" not in shown and "Kinwat" not in shown and shown["Umri"] >= 4
    assert all(n >= settings.SMALL_CELL_MIN for n in shown.values()) and s["withheld"]["talukas"] >= 1
    assert all(d["received"] >= settings.SMALL_CELL_MIN for d in s["by_department"])
    assert s["totals"]["received"] == count(db) and s["small_cell_min"] == settings.SMALL_CELL_MIN
    for value in s["totals"].values():
        assert value is None or value == 0 or value >= settings.SMALL_CELL_MIN
    text_out = client.get("/api/public/stats").text
    assert "NVR-" not in text_out and "Ramesh" not in text_out and "category" not in text_out


def test_cost_meter_counts_tokens_and_prices_only_when_set(client, file_ticket, monkeypatch):
    for _ in range(3):
        file_ticket(draft(), category("C001"))
    c = client.get("/api/public/cost").json()
    assert c["complaints"] >= 3 and c["avg_input_tokens"] > 0 and c["avg_output_tokens"] > 0
    assert c["avg_cost_usd"] is None and c["price_usd_per_million"] is None  # no price is made up
    monkeypatch.setattr(settings, "LLM_PRICE_INPUT_USD", 1.0)
    monkeypatch.setattr(settings, "LLM_PRICE_OUTPUT_USD", 2.0)
    monkeypatch.setattr(settings, "USD_INR", 100.0)
    c = client.get("/api/public/cost").json()
    expected = (c["avg_input_tokens"] + 2 * c["avg_output_tokens"]) / 1e6
    assert c["avg_cost_usd"] == pytest.approx(expected, rel=0.02) and c["avg_cost_inr"] == pytest.approx(expected * 100, rel=0.02)
