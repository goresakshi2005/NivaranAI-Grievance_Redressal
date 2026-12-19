"""Intake agent (spec 9.5 `intake_normalise`): conversation -> IntakeDraft. Runs once per citizen message,
before any ticket exists."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app.agents.schemas import IntakeDraft, StoredDraft
from app.i18n.templates import intake_text
from app.services.identity import mask_pii
from app.services.llm import LLMUnavailable, call_structured
from app.services.places import taluka_of

PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "intake.md"
MAX_TOKENS = 2048
# After this many questions the citizen may file anyway, unless we still do not know what the problem is.
MAX_CLARIFYING_QUESTIONS = 2
NOT_REDACTED = "[Not processed by AI. Read the original text.]"
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


@dataclass(frozen=True)
class IntakeResult:
    draft: StoredDraft
    model: str | None
    error: str | None = None
    usage: dict[str, int] = field(default_factory=dict)


@lru_cache(maxsize=1)
def _template() -> str:
    return PROMPT.read_text(encoding="utf-8")


def match_taluka(value: str | None, talukas: list[str]) -> str | None:
    wanted = (value or "").strip().casefold()
    return next((t for t in talukas if t.casefold() == wanted), None)


def _user_content(turns: list[dict], language: str | None = None) -> str:
    *earlier, current = turns
    lines = [f"Language chosen in the app: {language}"] if language else []
    lines += [f"[{t['role']}]: {t['text']}" for t in earlier]
    return "\n".join([*lines, f"Current message: {current['text']}"])


def citizen_text(turns: list[dict]) -> str:
    return "\n".join(t["text"] for t in turns if t["role"] == "citizen")


def _fallback_draft(turns: list[dict], language: str | None) -> StoredDraft:
    """No AI available: keep the citizen's own words and let them file for a human officer. Names cannot be
    masked without the AI, so the redacted text is a fixed placeholder rather than a leak."""
    text = citizen_text(turns)
    lang = language or ("mr" if DEVANAGARI.search(text) else "en")
    return StoredDraft(
        language=lang, description_en=text, description_original=text, description_redacted=NOT_REDACTED,
        category_guess="", taluka=None, locality=None, urgency="medium", affected_scope="individual",
        sentiment="calm", risk_signals=[], injection_suspected=False, missing_fields=[],
        clarifying_question=None, confirmation_summary=intake_text("AI_UNAVAILABLE_SUMMARY", lang),
        llm_unavailable=True,
    )


def _trace_view(draft: IntakeDraft) -> dict:
    """No text and no place: at this point nobody knows yet whether the complaint is sensitive."""
    shown = {"language", "taluka", "urgency", "affected_scope", "sentiment", "risk_signals", "injection_suspected", "missing_fields"}
    return {"output": draft.model_dump(include=shown)}


def intake_normalise(
    turns: list[dict], talukas: list[str], language: str | None = None, known_names: tuple[str | None, ...] = (),
    localities: dict[str, str] | None = None,
) -> IntakeResult:
    """`turns` ends with the citizen's current message."""
    system = _template().replace("{talukas}", ", ".join(talukas)).replace(
        "{localities}", ", ".join(sorted(localities or {})) or "none")
    try:
        result = call_structured(
            system, _user_content(turns, language), IntakeDraft, max_tokens=MAX_TOKENS, name="intake_agent", trace_view=_trace_view
        )
    except LLMUnavailable as exc:
        return IntakeResult(_fallback_draft(turns, language), model=None, error=exc.code)

    draft = StoredDraft(**result.output.model_dump())
    named_taluka = draft.taluka
    draft.taluka = match_taluka(named_taluka, talukas)
    draft.locality = (draft.locality or "").strip() or None
    # People name their locality and assume the rest. The citizen sees the result and can correct it.
    if not named_taluka:
        draft.taluka = taluka_of(draft.locality, localities or {})
    draft.description_redacted = mask_pii(draft.description_redacted, known_names)

    asked = sum(1 for t in turns if t["role"] == "assistant")
    give_up_asking = asked >= MAX_CLARIFYING_QUESTIONS and "description" not in draft.missing_fields
    draft.needs_clarification = bool(draft.missing_fields) and not give_up_asking
    if draft.needs_clarification:
        draft.clarifying_question = draft.clarifying_question or intake_text("CLARIFY_DEFAULT", draft.language)
    else:
        draft.clarifying_question = None
    return IntakeResult(draft, model=result.model, usage=result.usage)
