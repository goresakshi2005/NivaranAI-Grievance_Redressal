"""The citizen's "why was it sent here?" card (spec 9.4, 11.3). The AI only rephrases facts from the database, and its
text is checked before it is shown. For a ticket that is or might be sensitive the fixed text is used, without topic or
department."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.nodes.intake import DEVANAGARI
from app.agents.schemas import WhyCard
from app.db.models import AuditLog, Category, Department, Ticket
from app.i18n.templates import WHY, WHY_REASON, localized
from app.observability import flush, trace
from app.services.audit import write_audit
from app.services.llm import LLMUnavailable, call_structured, usage_field

PROMPT = Path(__file__).resolve().parents[1] / "agents" / "prompts" / "why_card.md"
LANGUAGES = {"en": "English", "hi": "Hindi (Devanagari script)", "mr": "Marathi (Devanagari script)"}
MAX_TOKENS = 1024
MAX_CHARACTERS = 900


@lru_cache(maxsize=1)
def _template() -> str:
    return PROMPT.read_text(encoding="utf-8")


def _facts(db: Session, ticket: Ticket) -> dict:
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    private = ticket.identity_protected or category is None
    department = db.get(Department, ticket.department_id) if ticket.assignee and not private else None
    evidence = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket.ticket_id, AuditLog.step == "case_memory")
                         .order_by(AuditLog.audit_id.desc()).limit(1))
    return {
        "private": private, "rule": ticket.gate_rule_ids[0], "officer": ticket.route == "human",
        "category": None if private else category.subcategory,
        "department": department and department.department_name,
        "sla_days": None if private else ticket.sla_days,
        "case_ids": [] if private or not evidence else evidence.retrieved_case_ids or [],
    }


def _fixed_text(facts: dict, language: str) -> str:
    reason = localized(WHY_REASON[facts["rule"]], language)
    parts = [
        facts["category"] and localized(WHY["MATCHED"], language, category=facts["category"]),
        facts["department"] and localized(WHY["SENT"], language, department=facts["department"]),
        facts["officer"] and localized(WHY["OFFICER"], language, reason=reason),
        facts["sla_days"] and localized(WHY["SLA"], language, sla_days=facts["sla_days"]),
        facts["officer"] and facts["case_ids"] and localized(WHY["SIMILAR"], language, count=len(facts["case_ids"])),
    ]
    return " ".join(p for p in parts if p)


def _acceptable(text: str, facts: dict, language: str) -> bool:
    """No number that was not given (that would be an invented fact), the right script, and a sensible length."""
    allowed = {str(facts["sla_days"]), str(len(facts["case_ids"]))}
    allowed |= set(re.findall(r"\d+", f"{facts['category']} {facts['department']}"))
    numbers = {"".join(str(unicodedata.digit(d)) for d in n) for n in re.findall(r"\d+", text)}
    script_ok = bool(DEVANAGARI.search(text)) == (language != "en")
    return bool(text.strip()) and numbers <= allowed and script_ok and len(text) <= MAX_CHARACTERS


def _ask_ai(ticket: Ticket, facts: dict) -> tuple[str, str, dict[str, int]]:
    user = "\n".join([
        f"category: {facts['category']}",
        f"department: {facts['department'] or 'not assigned yet'}",
        f"policy rule in plain words: {localized(WHY_REASON[facts['rule']], 'en') if facts['officer'] else 'routine category, handled without delay'}",
        f"a human officer reviews it: {'yes' if facts['officer'] else 'no'}",
        f"SLA in days: {facts['sla_days']}",
        f"number of similar past cases: {len(facts['case_ids'])}",
    ])
    answer = call_structured(
        _template().replace("{language}", LANGUAGES[ticket.language]), user, WhyCard, effort="medium", max_tokens=MAX_TOKENS,
        name="why_card_agent", trace_view=lambda card: {"input": user, "output": card.model_dump()},
    )
    return answer.output.text.strip(), answer.model, answer.usage


def why_card(db: Session, ticket: Ticket) -> dict:
    """Written once per situation: the AI text is kept in the audit log and reused until the facts change."""
    facts = _facts(db, ticket)
    result = {
        "rule_ids": ticket.gate_rule_ids, "category": facts["category"], "department": facts["department"],
        "similar_case_ids": facts["case_ids"],
    }
    if facts["private"]:
        return {"text": _fixed_text(facts, ticket.language), "ai_generated": False, **result}

    key = {k: v for k, v in facts.items() if k != "private"} | {"language": ticket.language}
    saved = db.scalar(select(AuditLog).where(
        AuditLog.ticket_id == ticket.ticket_id, AuditLog.step == "why_card", AuditLog.action == "explained"
    ).order_by(AuditLog.audit_id.desc()).limit(1))
    if saved and saved.output["facts"] == key:
        return {"text": saved.output["text"], "ai_generated": True, **result}

    text, outcome = _fixed_text(facts, ticket.language), None
    with trace(ticket.ticket_id, "why-card", session_id=ticket.ticket_id, trace_id=ticket.langfuse_trace_id):
        audit = dict(
            actor_type="AI_SYSTEM", actor_id="why_card_agent", step="why_card", ticket_id=ticket.ticket_id,
            affected_record=f"tickets/{ticket.ticket_id}",
        )
        try:
            ai_text, model, usage = _ask_ai(ticket, facts)
            if _acceptable(ai_text, facts, ticket.language):
                text, outcome = ai_text, dict(action="explained", model=model, output={"facts": key, "text": ai_text, **usage_field(usage)},
                                              reason="Explained the routing to the citizen from the recorded facts.")
            else:
                outcome = dict(action="explanation_refused", model=model, output=usage_field(usage) or None,
                               reason="The AI text did not match the facts given, so the fixed text was shown.")
        except LLMUnavailable as exc:
            if exc.code != "no_api_key":
                outcome = dict(action="explanation_failed", rule_id="R7_LLM_UNAVAILABLE",
                               reason=f"The AI was not available ({exc.code}), so the fixed text was shown.")
        if outcome:
            write_audit(db, **audit, **outcome)
            db.commit()
    flush()
    return {"text": text, "ai_generated": bool(outcome and outcome["action"] == "explained"), **result}
