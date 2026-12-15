"""Code-side checks on the classifier's answer (spec 9.3)."""
from __future__ import annotations

import pytest

from app.agents.nodes.classify import post_validate
from app.agents.schemas import CategoryAlternative, Classification

KNOWN = {"C001", "C002", "C003"}


def answer(category_id, confidence, *alternatives) -> Classification:
    return Classification(
        category_id=category_id, confidence=confidence, rationale="r",
        alternatives=[CategoryAlternative(category_id=i, confidence=c) for i, c in alternatives],
    )


def test_clear_answer_is_kept():
    r = post_validate(answer("C001", 0.93, ("C002", 0.2)), KNOWN)
    assert (r.category_id, r.confidence) == ("C001", 0.93)


def test_unknown_category_becomes_null():
    r = post_validate(answer("C999", 0.99), KNOWN)
    assert r.category_id is None and r.confidence == 0.0


@pytest.mark.parametrize(("runner_up", "expected"), [(0.85, 0.75), (0.75, 0.75), (0.74, 0.9)])
def test_close_runner_up_caps_confidence(runner_up, expected):
    assert post_validate(answer("C001", 0.9, ("C002", runner_up)), KNOWN).confidence == expected


def test_cap_never_raises_confidence():
    assert post_validate(answer("C001", 0.6, ("C002", 0.6)), KNOWN).confidence == 0.6


def test_bad_alternatives_are_ignored():
    r = post_validate(answer("C001", 0.9, ("C001", 0.9), ("C999", 0.9)), KNOWN)
    assert r.confidence == 0.9 and r.alternatives == []


def test_confidence_is_clamped():
    assert post_validate(answer("C001", 7.0), KNOWN).confidence == 1.0
