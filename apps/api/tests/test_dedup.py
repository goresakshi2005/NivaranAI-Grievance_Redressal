"""Duplicate grouping (spec 8.6, 16 C, 17.1)."""
from __future__ import annotations

import datetime as dt
import json

import pytest
from sqlalchemy import select, text

from app.config import settings
from app.db.models import Incident, Ticket
from app.services import duplicates
from app.services.duplicates import Candidate, threshold_for
from app.services.embeddings import embed_text
from app.services.places import known_localities, same_locality, taluka_of
from tests.conftest import REPO_ROOT
from tests.test_graph import CHILD, OFFICER, category, draft

LEAKS = [
    "Water has been flowing from the main pipeline in Vazirabad for two days, the whole road is under water.",
    "The pipeline is leaking near Vazirabad chowk, a lot of water is being wasted.",
    "The pipeline has burst in Vazirabad, Nanded, and water has accumulated on the road.",
]


def leak(i: int = 0, **over):
    base = dict(description_en=LEAKS[i], description_redacted=LEAKS[i], locality="Vazirabad", taluka="Nanded",
                affected_scope="street", urgency="medium")
    return draft(**(base | over))


def templates(filed) -> list[str]:
    return [n["template_id"] for n in filed.packet()["notifications"] if n["channel"] == "app"]


# --- places ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("a", "b", "same_taluka", "expected"), [
    ("Vazirabad", "vazirabad", False, True),
    ("Vazirabad chowk", "Vazirabad", False, True),
    ("Loha", "Loha Town", False, True),
    ("Vazirabad", "Wazirabad", True, True),
    ("Wajirabad", "Vazirabad chowk", True, True),  # how the real AI wrote one place in two reports
    ("Vajeerabad", "Wazirabad", False, True),
    ("Degloor", "Deglur", False, True),
    ("Mukhed Town", "Mudkhed Town", False, False),  # different towns in different talukas
    ("Vazirabad", "CIDCO", True, False),
    (None, "CIDCO", True, False),
    ("Town", "CIDCO", True, False),
])
def test_same_locality(a, b, same_taluka, expected):
    assert same_locality(a, b, same_taluka=same_taluka) is expected


def test_taluka_is_found_from_a_known_locality(db):
    known = known_localities(db)
    assert len(known) == 51
    assert taluka_of("Vazirabad chowk", known) == "Nanded"
    assert taluka_of("Nowhere", known) is None and taluka_of(None, known) is None
    assert taluka_of("X", {"X": "A"}) == "A" and taluka_of("X Y", {"X": "A", "Y": "B"}) is None


# --- thresholds ----------------------------------------------------------------------------------------------

def test_thresholds_by_place():
    same, taluka = settings.DEDUP_SIMILARITY_SAME_LOCALITY, settings.DEDUP_SIMILARITY_SAME_TALUKA
    assert threshold_for("Nanded", "Vazirabad", "Nanded", "Vazirabad") == same
    assert threshold_for("Nanded", "Vazirabad", "Nanded", "CIDCO") == taluka
    assert threshold_for("Nanded", "Vazirabad", "Loha", "Vazirabad") is None
    assert threshold_for("Nanded", "Vazirabad", None, None) is None
    assert threshold_for(None, None, "Nanded", "Vazirabad") == duplicates.NO_LOCATION_THRESHOLD
    assert threshold_for(None, "Vazirabad", "Nanded", "Vazirabad") == same


def test_boundary_is_inclusive():
    assert Candidate(None, 0.65, 0.65).matches and not Candidate(None, 0.6499, 0.65).matches


def test_calibration_still_holds():
    """If the model or the cut-off changes, this shows whether grouping still works (scripts/calibrate_dedup.py)."""
    groups = json.loads((REPO_ROOT / "apps/api/tests/dedup_pairs.json").read_text(encoding="utf-8"))["groups"]
    cut = settings.DEDUP_SIMILARITY_SAME_LOCALITY
    joined = wrong = 0
    for g in groups:
        first = [embed_text(t) for t in g["incidents"][0]]
        other = embed_text(g["incidents"][1][0])
        score = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
        joined += sum(any(score(first[n], v) >= cut for v in first[:n]) for n in (1, 2))
        wrong += sum(score(other, v) >= cut for v in first)
    assert joined >= 12 and wrong <= 5  # of 16 later reports, and of 24 look-alike pairs


# --- scenario C ------------------------------------------------------------------------------------------------

def test_scenario_c_one_incident_three_tickets(client, file_ticket):
    first = file_ticket(leak(0, taluka=None), category("C003"))
    alone = first.packet()
    assert alone["incident"]["count"] == 1 and "DUPLICATE_LINKED" not in templates(first)
    second = file_ticket(leak(1, locality="Vazirabad chowk", taluka=None), category("C003"))
    # file_ticket moves earlier tickets only once, when the fixture starts, so these three stay together
    third = file_ticket(leak(2, locality="Wazirabad"), category("C003"))

    packets = [t.packet() for t in (first, second, third)]
    assert len({p["incident"]["id"] for p in packets}) == 1 and packets[0]["incident"]["count"] == 3
    assert len({p["ticket_id"] for p in packets}) == 3
    assert all(p["status"] == "ASSIGNED" for p in packets)  # every ticket is still handled
    assert packets[0]["taluka"] == "Nanded"  # worked out from the locality
    assert packets[0]["priority_score"] > alone["priority_score"]
    for t in (first, second, third):
        assert templates(t).count("DUPLICATE_LINKED") == 1
        assert t.seen_by_citizen()["incident_summary"] == {"ticket_count": 3}
    assert packets[2]["webhooks"][0]["payload"]["incident_ticket_count"] == 3

    incident = next(i for i in client.get("/api/incidents", headers=OFFICER).json() if i["display_id"] == packets[0]["incident"]["id"])
    assert [t["ticket_id"] for t in incident["tickets"]] == [t.id for t in (first, second, third)]
    assert incident["status"] == "OPEN" and incident["confirmed_by_officer"] is False


def test_closing_one_ticket_leaves_the_others_open(client, file_ticket, db):
    a, b = file_ticket(leak(0), category("C003")), file_ticket(leak(1), category("C003"))
    a.department_completes(), a.confirm()
    assert a.packet()["status"] == "CLOSED" and b.packet()["status"] == "ASSIGNED"
    incident_id = db.get(Ticket, b.id).incident_id
    assert db.get(Incident, incident_id).status == "OPEN"
    b.department_completes(), b.confirm()
    db.expire_all()
    assert db.get(Incident, incident_id).status == "RESOLVED"
    assert file_ticket(leak(2), category("C003")).packet()["incident"]["count"] == 1  # finished tickets are not matched


@pytest.mark.parametrize("other", [
    (leak(1), category("C004")),  # another category
    (leak(1, locality="CIDCO"), category("C003")),  # another locality, not near-identical
    (leak(1, taluka="Loha", locality="Loha Town"), category("C003")),  # another taluka
    (draft(description_en="My income certificate is late.", taluka="Nanded", locality="Vazirabad"), category("C003")),  # other words
])
def test_not_duplicates(file_ticket, other):
    a, b = file_ticket(leak(0), category("C003")), file_ticket(*other)
    assert a.packet()["incident"]["id"] != b.packet()["incident"]["id"]


def test_window(file_ticket, db):
    a = file_ticket(leak(0), category("C003"))
    hours = int(duplicates.window_for(db, "C003").total_seconds() // 3600) + 1
    db.execute(text("UPDATE tickets SET created_at = created_at - make_interval(hours => :h) WHERE ticket_id = :t"), {"h": hours, "t": a.id})
    db.commit()
    assert file_ticket(leak(1), category("C003")).packet()["incident"]["count"] == 1


def test_individual_problem_opens_no_incident(file_ticket):
    assert file_ticket(leak(0, affected_scope="individual"), category("C003")).packet()["incident"] is None


def test_unclassified_ticket_is_not_grouped(file_ticket):
    assert file_ticket(leak(0), category(None, 0.1)).packet()["incident"] is None


# --- sensitive tickets ---------------------------------------------------------------------------------------------

def test_sensitive_groups_are_visible_to_officers_only(client, file_ticket):
    a, b = file_ticket(draft(**CHILD), category("C018", 0.96)), file_ticket(draft(**CHILD), category("C018", 0.96))
    assert a.packet()["incident"]["count"] == 2
    for t in (a, b):
        assert "DUPLICATE_LINKED" not in templates(t) and t.seen_by_citizen()["incident_summary"] is None
        assert t.packet()["status"] == "UNDER_REVIEW"


# --- the note before filing ------------------------------------------------------------------------------------------

@pytest.fixture
def start_draft(client, fake_llm):
    def _start(intake):
        fake_llm(intake)
        headers = {"X-Citizen-Id": client.post("/api/citizens", json={}).json()["citizen_id"]}
        session = client.post("/api/intake/sessions", json={}, headers=headers).json()["session_id"]
        reply = client.post(f"/api/intake/{session}/message", json={"text": "x"}, headers=headers).json()
        return reply["similar_open_count"], client.get(f"/api/intake/{session}/similar", headers=headers).json()
    return _start


def test_note_counts_similar_open_complaints(file_ticket, start_draft):
    filed = {file_ticket(leak(0), category("C003")).id, file_ticket(leak(1), category("C003")).id}
    count, rows = start_draft(leak(2))
    assert count == 2 and {r["ticket_id"] for r in rows} == filed
    assert set(rows[0]) == {"ticket_id", "locality", "created_at", "status"}
    assert start_draft(leak(2, taluka="Loha", locality="Loha Town"))[0] == 0


def test_note_never_reveals_sensitive_or_unclassified_tickets(file_ticket, start_draft):
    file_ticket(draft(**CHILD), category("C018", 0.96))
    file_ticket(leak(0), category(None, 0.1))
    assert start_draft(draft(**CHILD | {"risk_signals": []})) == (0, [])
    assert start_draft(draft(**CHILD)) == (0, [])
    assert start_draft(leak(1)) == (0, [])


# --- officer ---------------------------------------------------------------------------------------------------------

def test_officer_confirms_and_unlinks(client, file_ticket):
    a, b = file_ticket(leak(0), category("C003")), file_ticket(leak(1), category("C003"))
    assert a.act("confirm_incident").status_code == 200 and b.packet()["incident"]["confirmed"]
    before = a.packet()["priority_score"]
    assert b.act("unlink_incident").status_code == 200
    assert b.packet()["incident"] is None and b.packet()["status"] == "ASSIGNED"
    assert a.packet()["incident"]["count"] == 1 and a.packet()["priority_score"] < before
    assert b.act("unlink_incident").status_code == 409
    assert client.get("/api/incidents").status_code == 401


def test_officer_priority_survives_a_growing_incident(file_ticket):
    a = file_ticket(leak(0), category("C003"))
    a.act("set_priority", priority="LOW")
    file_ticket(leak(1), category("C003"))
    p = a.packet()
    assert p["incident"]["count"] == 2 and p["priority_label"] == "LOW"


def test_official_places_stay_apart(db):
    """Matching by sound must not merge different official localities, except the one listed in two spellings."""
    from itertools import combinations
    known = known_localities(db)
    merged = {(a, b) for a, b in combinations(sorted(known), 2) if same_locality(a, b, same_taluka=known[a] == known[b])}
    assert merged == {("Vazirabad", "Wazirabad")}
