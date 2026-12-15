"""Case memory (spec 9.3, 9.5): retrieval from the real history and checks on the AI's summary."""
from __future__ import annotations

import pytest

from app.agents.nodes.case_memory import retrieve_cases, validate_evidence
from app.agents.schemas import EvidenceSummary
from app.services.embeddings import embed_text
from app.services.llm import LLMUnavailable
from tests.test_graph import category, draft

CASES = [{"grievance_id": "GRV-1", "duration_days": 4}, {"grievance_id": "GRV-2", "duration_days": 10}, {"grievance_id": "GRV-3", "duration_days": None}]


def evidence(ids, days=None, confidence="high") -> EvidenceSummary:
    return EvidenceSummary(summary="Repaired.", typical_resolution_days=days, cited_case_ids=ids, confidence=confidence)


def test_invented_case_ids_are_dropped():
    r = validate_evidence(evidence(["GRV-2", "GRV-999", "GRV-2"]), CASES)
    assert r.cited_case_ids == ["GRV-2"] and r.confidence == "high"


def test_no_valid_citation_means_low_confidence():
    assert validate_evidence(evidence(["GRV-999"]), CASES).confidence == "low"


@pytest.mark.parametrize(("days", "kept"), [(7, 7), (4, 4), (3, None), (30, None), (None, None)])
def test_duration_must_be_supported_by_the_cases(days, kept):
    assert validate_evidence(evidence(["GRV-1"], days), CASES).typical_resolution_days == kept


def test_retrieval_prefers_the_category_then_tops_up(db):
    vector = embed_text("The main water pipeline is leaking on the road.")
    assert {c["category_id"] for c in retrieve_cases(db, vector, "C003", 5)} == {"C003"}
    cases = retrieve_cases(db, vector, "C014", 10)  # fewer than 10 past cases in this category
    own = [c["category_id"] == "C014" for c in cases]
    assert len(cases) == 10 and own == sorted(own, reverse=True) and 0 < sum(own) < 10
    assert len({c["grievance_id"] for c in cases}) == 10
    assert len(retrieve_cases(db, vector, None, 5)) == 5


def test_officer_sees_real_cases_and_the_prompt_is_redacted(file_ticket):
    t = file_ticket(draft(), category("C001"), evidence=evidence(["GRV-999"], 6))
    p = t.packet()
    assert len(p["retrieved_cases"]) == 5 and all(c["grievance_id"].startswith("GRV-") for c in p["retrieved_cases"])
    assert p["evidence_summary"]["cited_case_ids"] == [] and p["evidence_summary"]["confidence"] == "low"
    row = next(a for a in p["audit"] if a["step"] == "case_memory")
    assert row["retrieved_case_ids"] == [c["grievance_id"] for c in p["retrieved_cases"]] and row["model"] == "fake-model"
    _, user = t.calls[2]
    assert draft().description_redacted in user and all(c["grievance_id"] in user for c in p["retrieved_cases"])


def test_failed_summary_sends_a_routine_ticket_to_a_human(file_ticket, webhook):
    p = file_ticket(draft(), category("C001"), evidence=LLMUnavailable("timeout")).packet()
    assert p["route"] == "human" and p["status"] == "UNDER_REVIEW" and p["gate_rule_ids"] == ["R7_LLM_UNAVAILABLE"]
    assert len(p["retrieved_cases"]) == 5 and p["evidence_summary"] is None and webhook.sent == []


def test_ai_down_still_retrieves_cases(file_ticket):
    p = file_ticket(LLMUnavailable("no_api_key"), text="रस्त्यावर मोठा खड्डा आहे").packet()
    assert len(p["retrieved_cases"]) == 5 and p["evidence_summary"] is None
    assert p["gate_rule_ids"] == ["R0_NO_CATEGORY", "R7_LLM_UNAVAILABLE"]
