"""Graph state (spec 9.1)."""
from __future__ import annotations

from typing import Literal, TypedDict


class GraphState(TypedDict, total=False):
    ticket_id: str
    entry: Literal["new", "dispute"]
    draft: dict
    # classification
    category_id: str | None
    classification_confidence: float | None
    classification_rationale: str
    alternatives: list[dict]
    confidence_signals: dict | None  # the parts of the computed confidence
    out_of_scope_suspected: bool  # the classifier answered, and no category fitted
    text_public: bool  # may the public trace show the redacted text? Only for a known, non-sensitive category
    # policy
    route: Literal["auto", "human"]
    gate_rule_ids: list[str]
    identity_protected: bool
    department_id: str | None
    assignee: str | None
    sla_days: int | None
    # evidence: also kept in the audit row, where the officer view reads it
    retrieved_cases: list[dict]
    evidence_summary: dict | None
    # dedup
    incident_id: str | None
    duplicate_candidates: list[dict]
    newly_linked: list[str]  # tickets to tell that they now belong to a larger issue
    # decision
    priority_score: float
    priority_label: str
    actions_taken: list[str]
    decision_reason: str
    errors: list[str]  # codes only, never text from the complaint
