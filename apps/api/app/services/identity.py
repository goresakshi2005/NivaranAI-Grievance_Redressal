"""PII masking (spec 8.8). A regex pass that runs on top of the LLM's own redaction, whatever it returned.
`\\d` also matches Devanagari digits."""
from __future__ import annotations

import re
from collections.abc import Iterable

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\d)(?:\+?\d{2}[\s-]?|0)?\d(?:[\s-]?\d){9}(?!\d)")


def mask_pii(text: str, known_names: Iterable[str | None] = ()) -> str:
    text = EMAIL.sub("[EMAIL]", text)
    text = PHONE.sub("[PHONE]", text)
    for name in known_names:
        if name and len(name.strip()) >= 3:
            text = re.sub(rf"(?<!\w){re.escape(name.strip())}(?!\w)", "[NAME]", text, flags=re.IGNORECASE)
    return text
