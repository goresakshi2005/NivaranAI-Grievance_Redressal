"""Classification agent (spec 9.3, 9.5): complaint -> one row of the category master, with code-side checks."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select

from app.agents.nodes.intake import NOT_REDACTED
from app.agents.schemas import CategoryAlternative, Classification
from app.agents.state import GraphState
from app.config import settings
from app.db.models import Category
from app.db.session import SessionLocal
from app.observability import WITHHELD
from app.services.audit import write_audit
from app.services.llm import LLMUnavailable, call_structured, usage_field

PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "classify.md"
MAX_TOKENS = 1024
AMBIGUITY_MARGIN = 0.15  # spec 9.3: a close runner-up forces review
AMBIGUITY_CAP = 0.75


@lru_cache(maxsize=1)
def _template() -> str:
    return PROMPT.read_text(encoding="utf-8")


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def post_validate(raw: Classification, known_ids: set[str]) -> Classification:
    """Do not trust the LLM: unknown ids become null, and an ambiguous choice loses confidence."""
    category_id = raw.category_id if raw.category_id in known_ids else None
    alternatives = [
        CategoryAlternative(category_id=a.category_id, confidence=_clamp(a.confidence))
        for a in raw.alternatives if a.category_id in known_ids and a.category_id != category_id
    ][:2]
    confidence = _clamp(raw.confidence) if category_id else 0.0
    if category_id and any(round(confidence - a.confidence, 6) <= AMBIGUITY_MARGIN for a in alternatives):
        confidence = min(confidence, AMBIGUITY_CAP)
    return Classification(
        category_id=category_id, confidence=confidence, rationale=raw.rationale, alternatives=alternatives
    )


def _chosen_by_officer(state: GraphState) -> GraphState:
    """A coordination case: the officer picked the category, so there is nothing for the AI to guess."""
    category_id, reason = state["category_id"], "An officer chose this category."
    with SessionLocal() as db:
        category = db.get(Category, category_id)
        write_audit(
            db, actor_type="HUMAN_OFFICER", actor_id="officer", step="classify", action="classified",
            ticket_id=state["ticket_id"], affected_record=f"tickets/{state['ticket_id']}", confidence=1.0,
            output={"category_id": category_id}, reason=reason,
        )
        db.commit()
        public = not (category.sensitive or category.identity_hiding)
    return {"classification_confidence": 1.0, "classification_rationale": reason, "alternatives": [], "text_public": public}


@dataclass(frozen=True)
class Decision:
    result: Classification
    model: str
    model_confidence: float
    usage: dict[str, int]
    text_public: bool  # known, non-sensitive category and redacted text: the public trace may show it


def decide_category(draft: dict) -> Decision:
    """Asks the AI and checks its answer. Writes nothing. Raises LLMUnavailable."""
    # The redacted text reads the same for classification and keeps names out of the rationale, which is logged.
    redacted = draft["description_redacted"] != NOT_REDACTED
    description = draft["description_redacted"] if redacted else draft["description_en"]
    user = "\n".join([
        f"description: {description}",
        f"category_guess: {draft['category_guess'] or 'none'}",
        f"locality: {draft['locality'] or 'unknown'}",
        f"taluka: {draft['taluka'] or 'unknown'}",
    ])
    with SessionLocal() as db:
        rows = db.scalars(select(Category).order_by(Category.category_id)).all()
        master = "\n".join(f"{c.category_id} | {c.category} | {c.subcategory}" for c in rows)
        known_ids = {c.category_id for c in rows}
        routine = {c.category_id for c in rows if not (c.sensitive or c.identity_hiding)}

    def trace_view(raw: Classification) -> dict:
        shown = redacted and raw.category_id in routine
        fields = raw.model_dump() if shown else raw.model_dump(exclude={"rationale"})
        return {"input": user if shown else WITHHELD, "output": fields}

    answer = call_structured(
        _template().replace("{categories}", master), user, Classification, max_tokens=MAX_TOKENS, name="classify_agent",
        trace_view=trace_view,
    )
    result = post_validate(answer.output, known_ids)
    rationale = result.rationale if redacted else "Matched from the citizen's original text (not quoted here)."
    return Decision(
        result.model_copy(update={"rationale": rationale or "No reason given."}), answer.model, answer.output.confidence, answer.usage,
        redacted and result.category_id in routine,
    )


def classify(state: GraphState) -> GraphState:
    if state.get("category_id"):
        return _chosen_by_officer(state)
    draft = state["draft"]
    audit = dict(
        actor_type="AI_SYSTEM", actor_id="classify_agent", step="classify", ticket_id=state["ticket_id"],
        affected_record=f"tickets/{state['ticket_id']}", input_summary=draft["description_redacted"],
    )
    try:
        decision = decide_category(draft)
    except LLMUnavailable as exc:
        with SessionLocal() as db:
            write_audit(
                db, **audit, model=settings.llm_model, action="classify_failed", rule_id="R7_LLM_UNAVAILABLE",
                reason=f"AI classification was not available ({exc.code}); a human officer will choose the category.",
            )
            db.commit()
        return {
            "category_id": None, "classification_confidence": None, "alternatives": [],
            "errors": [*state.get("errors", []), f"classify:{exc.code}"],
        }

    result = decision.result
    alternatives = [a.model_dump() for a in result.alternatives]
    with SessionLocal() as db:
        write_audit(
            db, **audit, model=decision.model, confidence=result.confidence,
            action="classified" if result.category_id else "no_category",
            output={"category_id": result.category_id, "alternatives": alternatives, "model_confidence": decision.model_confidence,
                    **usage_field(decision.usage)},
            reason=result.rationale,
        )
        db.commit()
    return {
        "category_id": result.category_id,
        "classification_confidence": result.confidence if result.category_id else None,
        "classification_rationale": result.rationale, "alternatives": alternatives, "text_public": decision.text_public,
    }
