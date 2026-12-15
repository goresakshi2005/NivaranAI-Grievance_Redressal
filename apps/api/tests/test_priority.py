"""Priority formula (spec 8.5)."""
from __future__ import annotations

from app.services.priority import LEVELS, priority


def test_formula_values():
    assert priority("HIGH", "high", "street") == (45.0, "HIGH")  # scenario A, as spec 16 expects
    assert priority("HIGH", "high", "street", 1) == (48.0, "HIGH")
    assert priority("HIGH", "high", "village_or_ward") == (51.0, "CRITICAL")
    assert priority("CRITICAL", "high", "individual") == (52.0, "CRITICAL")  # scenario B
    assert priority("MEDIUM", "low", "individual") == (24.0, "MEDIUM")
    assert priority("LOW", "low", "individual") == (14.0, "LOW")


def test_label_never_below_category_floor():
    for floor in LEVELS:
        _, label = priority(floor, "low", "individual")
        assert LEVELS.index(label) >= LEVELS.index(floor)


def test_affected_term_grows_with_incident_then_caps():
    scores = [priority("LOW", "low", "individual", n)[0] for n in (0, 1, 3, 7, 100)]
    assert scores == [14.0, 17.0, 20.0, 23.0, 23.0]


def test_unclassified_ticket_still_gets_a_priority():
    assert priority(None, "high", "village_or_ward") == (41.0, "HIGH")
