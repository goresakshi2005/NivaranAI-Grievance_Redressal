"""The citizen's "why?" card (spec 9.4, 11.3): facts only, and nothing revealing for sensitive tickets."""
from __future__ import annotations

import json

import pytest

from app.agents.schemas import WhyCard
from app.i18n.templates import WHY, WHY_REASON
from app.agents.nodes.policy_gate import RULES
from app.services.llm import LLMUnavailable
from app.services.why_card import _acceptable
from tests.test_graph import CHILD, category, draft

FACTS = {"sla_days": 5, "case_ids": ["a"] * 5, "category": "Potholes / damaged roads", "department": "Public Works Department"}


@pytest.mark.parametrize(("text", "language", "ok"), [
    ("Sent to Public Works. The set time is 5 days.", "en", True),
    ("तुमची तक्रार पाठवली आहे. कालावधी ५ दिवस.", "mr", True),
    ("It will be fixed in 2 days.", "en", False),  # an invented number
    ("ती २ दिवसांत सुटेल.", "mr", False),
    ("Sent to Public Works.", "mr", False),  # wrong language
    ("तुमची तक्रार", "en", False),
    ("  ", "en", False),
    ("x" * 901, "en", False),
])
def test_ai_text_is_checked(text, language, ok):
    assert _acceptable(text, FACTS, language) is ok


def test_ai_text_is_used_once_and_reused(file_ticket, fake_llm):
    t = file_ticket(draft(), category("C001"))
    calls = fake_llm(WhyCard(text="Your complaint went to Public Works. The set time is 5 days."))
    first = t.why().json()
    assert first["ai_generated"] and first["text"].startswith("Your complaint went")
    assert first["category"] == "Potholes / damaged roads" and first["department"] == "Public Works Department"
    assert len(first["similar_case_ids"]) == 5 and first["rule_ids"] == ["R_AUTO_OK"]
    system, user = calls[0]
    assert "English" in system and "Public Works Department" in user and draft().description_redacted not in user
    assert t.why().json() == first and len(calls) == 1


def test_new_facts_get_a_new_text(file_ticket, fake_llm):
    t = file_ticket(draft(), category("C001"))
    t.department_completes()
    fake_llm(WhyCard(text="First text."))
    assert t.why().json()["text"] == "First text."
    t.dispute()
    fake_llm(WhyCard(text="An officer checks it because you told us it is not fixed."))
    assert t.why().json()["text"].startswith("An officer")


@pytest.mark.parametrize("reply", [LLMUnavailable("timeout"), WhyCard(text="Fixed in 2 days, promised.")])
def test_fixed_text_when_the_ai_fails_or_invents(file_ticket, fake_llm, reply):
    t = file_ticket(draft(language="mr"), category("C001", 0.5))
    fake_llm(reply)
    card = t.why().json()
    assert not card["ai_generated"] and "तक्रार अधिकारी" in card["text"] and "5 दिवस" in card["text"]
    assert "promised" not in card["text"]


def test_sensitive_card_reveals_nothing_and_asks_no_ai(file_ticket, fake_llm):
    t = file_ticket(draft(**CHILD), category("C018", 0.96))
    t.act("approve_assignment")
    calls = fake_llm()
    card = t.why().json()
    assert calls == [] and card["category"] is None and card["department"] is None and card["similar_case_ids"] == []
    assert "child" not in json.dumps(card).lower() and "always handled by a person" in card["text"]


def test_unclassified_card(file_ticket):
    card = file_ticket(draft(), category(None, 0.1)).why().json()
    assert card["category"] is None and "no official category" in card["text"]


def test_only_the_owner_sees_it(client, file_ticket):
    a, b = file_ticket(draft(), category("C001")), file_ticket(draft(), category("C001"))
    assert client.get(f"/api/grievances/{a.id}/why", headers=b.headers).status_code == 404


def test_every_rule_has_a_reason_in_three_languages():
    assert set(WHY_REASON) == set(RULES)
    assert all(set(t) == {"en", "hi", "mr"} for t in [*WHY.values(), *WHY_REASON.values()])
