"""Policy gate rules (spec 8.4, 17.1) over the real category master. Expected behaviour is derived from each
row's flags; no category id is treated specially."""
from __future__ import annotations

import csv
from types import SimpleNamespace

import pytest

from app.agents.nodes.policy_gate import RULES, evaluate_gate
from app.seed import load_csvs as L
from tests.conftest import DATA_DIR


def load(path=DATA_DIR / L.CATEGORY_FILE) -> dict[str, SimpleNamespace]:
    return {r["category_id"]: SimpleNamespace(**r) for r in L.read_csv(path, L.CATEGORY_COLUMNS, L.CATEGORY_BOOLS)}


MASTER = load()
ROUTINE = next(c for c in MASTER.values() if not c.sensitive)
SENSITIVE = next(c for c in MASTER.values() if c.sensitive)


def test_master_has_30_rows_and_5_flagged():
    assert len(MASTER) == 30
    assert sum(c.sensitive for c in MASTER.values()) == 5


@pytest.mark.parametrize("confidence", [0.95, 0.5])
@pytest.mark.parametrize("category_id", sorted(MASTER))
def test_all_categories(category_id, confidence):
    c = MASTER[category_id]
    gate = evaluate_gate(c, confidence)
    if c.sensitive:
        assert gate.route == "human" and gate.rule_ids[0] == "R1_SENSITIVE"
        assert gate.rule_ids[:3] == ["R1_SENSITIVE", "R2_IDENTITY_HIDING", "R3_AUTO_NOT_ALLOWED"]
        assert gate.identity_protected
    elif confidence == 0.95:
        assert gate.route == "auto" and gate.rule_ids == ["R_AUTO_OK"] and not gate.identity_protected
    else:
        assert gate.route == "human" and gate.rule_ids == ["R4_LOW_CONFIDENCE"]


def test_policy_comes_from_the_file(tmp_path):
    """Flip the flags of a routine row in a copy of the CSV: behaviour follows the file."""
    with (DATA_DIR / L.CATEGORY_FILE).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    row = next(r for r in rows if r["category_id"] == ROUTINE.category_id)
    row.update(sensitive="True")
    path = tmp_path / L.CATEGORY_FILE
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, L.CATEGORY_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    assert evaluate_gate(ROUTINE, 0.95).route == "auto"
    gate = evaluate_gate(load(path)[ROUTINE.category_id], 0.95)
    assert gate.route == "human" and gate.rule_ids == ["R1_SENSITIVE"] and gate.identity_protected


def test_each_flag_acts_on_its_own():
    flags = dict(sensitive=False, identity_hiding=False, auto_resolution_allowed=True)
    assert evaluate_gate(SimpleNamespace(**flags | {"identity_hiding": True}), 0.95).rule_ids == ["R2_IDENTITY_HIDING"]
    assert evaluate_gate(SimpleNamespace(**flags | {"auto_resolution_allowed": False}), 0.95).rule_ids == ["R3_AUTO_NOT_ALLOWED"]


@pytest.mark.parametrize(("kwargs", "rule"), [
    ({"risk_signals": ["threat_to_life"]}, "R5_RISK_SIGNAL"),
    ({"dispute": True}, "R6_DISPUTE_REOPENED"),
    ({"llm_failed": True}, "R7_LLM_UNAVAILABLE"),
    ({"injection_suspected": True}, "R8_PROMPT_INJECTION"),
])
def test_signals_send_a_routine_ticket_to_a_human(kwargs, rule):
    gate = evaluate_gate(ROUTINE, 0.99, **kwargs)
    assert gate.route == "human" and gate.rule_ids == [rule]


def test_no_category():
    gate = evaluate_gate(None, None)
    assert gate.route == "human" and gate.rule_ids == ["R0_NO_CATEGORY"]


def test_threshold_boundary_comes_from_config(monkeypatch):
    from app.config import settings
    assert evaluate_gate(ROUTINE, settings.GATE_CONFIDENCE_THRESHOLD).route == "auto"
    assert evaluate_gate(ROUTINE, settings.GATE_CONFIDENCE_THRESHOLD - 0.01).route == "human"
    assert evaluate_gate(ROUTINE, None).route == "human"
    monkeypatch.setattr(settings, "GATE_CONFIDENCE_THRESHOLD", 0.99)
    assert evaluate_gate(ROUTINE, 0.95).rule_ids == ["R4_LOW_CONFIDENCE"]


def test_all_matching_rules_are_kept_in_order():
    gate = evaluate_gate(SENSITIVE, 0.1, risk_signals=["violence"], injection_suspected=True, llm_failed=True, dispute=True)
    assert gate.rule_ids == [r for r in RULES if r not in ("R0_NO_CATEGORY", "R_AUTO_OK")]
