"""PII masking (spec 8.8, 17.1)."""
from __future__ import annotations

import pytest

from app.services.identity import mask_pii


@pytest.mark.parametrize("number", [
    "9876543210", "+91 9876543210", "+91-98765-43210", "09876543210", "98765 43210", "९८७६५४३२१०",
])
def test_phone_numbers_are_masked(number):
    assert mask_pii(f"call {number} now") == "call [PHONE] now"


def test_email_is_masked():
    assert mask_pii("write to ramesh.k+1@mail.example.in please") == "write to [EMAIL] please"


def test_ordinary_numbers_are_kept():
    text = "12-year-old boy, 3 days, 250 families, ward 14, NVR-000012, 2026-12-15"
    assert mask_pii(text) == text


def test_known_name_is_masked_as_a_whole_word():
    assert mask_pii("ramesh lives near Rameshwar road", ["Ramesh"]) == "[NAME] lives near Rameshwar road"
    assert mask_pii("Al said so", ["Al", None, ""]) == "Al said so"
