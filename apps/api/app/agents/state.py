"""Graph state (spec 9.1). M5 adds the evidence and dedup fields."""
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
    # policy
    route: Literal["auto", "human"]
    gate_rule_ids: list[str]
    identity_protected: bool
    department_id: str | None
    assignee: str | None
    sla_days: int | None
    # decision
    priority_score: float
    priority_label: str
    actions_taken: list[str]
    decision_reason: str
    errors: list[str]  # codes only, never text from the complaint
