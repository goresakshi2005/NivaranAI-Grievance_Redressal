"""Holistic priority score (spec 8.5)."""
from __future__ import annotations

from math import log2

LEVELS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
URGENCY = {"high": 3, "medium": 2, "low": 1}
SCOPE = {"individual": 0, "street": 1, "locality": 2, "village_or_ward": 3}
UNCLASSIFIED = "MEDIUM"  # used only while a ticket has no category (docs/DECISIONS.md #24)


def priority(default_priority: str | None, urgency: str, affected_scope: str, incident_count: int = 0) -> tuple[float, str]:
    floor = default_priority or UNCLASSIFIED
    sev = LEVELS.index(floor) + 1
    aff = min(3.0, log2(1 + incident_count))
    score = 10 * sev + 4 * URGENCY[urgency] + 3 * SCOPE[affected_scope] + 3 * aff
    label = "CRITICAL" if score >= 45 else "HIGH" if score >= 32 else "MEDIUM" if score >= 20 else "LOW"
    return round(score, 2), max(label, floor, key=LEVELS.index)


def raise_label(label: str, levels: int) -> str:
    """One level up per dispute, at most CRITICAL (spec 8.5)."""
    return LEVELS[min(LEVELS.index(label) + levels, len(LEVELS) - 1)]
