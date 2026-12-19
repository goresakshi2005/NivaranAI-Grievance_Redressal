"""Case memory (spec 9.5): similar past cases by vector search, then a short LLM summary of what was done."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.nodes.intake import NOT_REDACTED
from app.agents.schemas import EvidenceSummary
from app.agents.state import GraphState
from app.config import settings
from app.db.models import History, Ticket
from app.db.session import SessionLocal
from app.services.audit import write_audit
from app.services.embeddings import embed_text
from app.services.llm import LLMUnavailable, call_structured, usage_field

PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "evidence.md"
MAX_TOKENS = 1024


@lru_cache(maxsize=1)
def _prompt() -> str:
    return PROMPT.read_text(encoding="utf-8")


def retrieve_cases(db: Session, vector: list[float], category_id: str | None, k: int) -> list[dict]:
    """The k nearest past cases, same category first, topped up from the rest."""
    distance = History.embedding.cosine_distance(vector)
    base = select(History, distance).where(History.embedding.is_not(None)).order_by(distance, History.grievance_id)
    rows = list(db.execute(base.where(History.category_id == category_id).limit(k))) if category_id else []
    if len(rows) < k:
        rest = base.where(History.category_id != category_id) if category_id else base
        rows += list(db.execute(rest.limit(k - len(rows))))
    return [
        {
            "grievance_id": h.grievance_id, "category_id": h.category_id, "similarity": round(1 - float(d), 4),
            "complaint_text": h.complaint_text, "status": h.status, "resolution_text": h.resolution_text or None,
            "citizen_feedback": h.citizen_feedback or None,
            "duration_days": (h.resolution_date - h.submission_date).days if h.resolution_date else None,
        }
        for h, d in rows
    ]


def validate_evidence(raw: EvidenceSummary, cases: list[dict]) -> EvidenceSummary:
    """Keep only case ids that were retrieved, and a duration that those cases support."""
    known = {c["grievance_id"] for c in cases}
    cited = [i for i in dict.fromkeys(raw.cited_case_ids) if i in known]
    durations = [c["duration_days"] for c in cases if c["duration_days"] is not None]
    days = raw.typical_resolution_days
    if days is not None and not (durations and min(durations) <= days <= max(durations)):
        days = None
    return EvidenceSummary(
        summary=raw.summary, typical_resolution_days=days, cited_case_ids=cited,
        confidence=raw.confidence if cited else "low",
    )


def _user_content(description: str, cases: list[dict]) -> str:
    lines = [f"New complaint: {description}", "", "Past cases:"]
    for c in cases:
        duration = "not resolved" if c["duration_days"] is None else f"{c['duration_days']} days"
        lines.append(
            f"- {c['grievance_id']} | {c['complaint_text']} | status: {c['status']} | resolution: "
            f"{c['resolution_text'] or 'none'} | duration: {duration} | feedback: {c['citizen_feedback'] or 'none'}"
        )
    return "\n".join(lines)


def case_memory(state: GraphState) -> GraphState:
    ticket_id, draft = state["ticket_id"], state["draft"]
    vector = embed_text(draft["description_en"])
    with SessionLocal() as db:
        db.get(Ticket, ticket_id).embedding = vector
        cases = retrieve_cases(db, vector, state.get("category_id"), settings.RAG_TOP_K)
        db.commit()

    summary: EvidenceSummary | None = None
    model = error = None
    usage: dict[str, int] = {}
    redacted = draft["description_redacted"]
    if redacted == NOT_REDACTED or state.get("errors"):
        reason = f"Found {len(cases)} similar past cases. The AI was not available to summarise them."
    else:
        try:
            user = _user_content(redacted, cases)
            answer = call_structured(
                _prompt(), user, EvidenceSummary, max_tokens=MAX_TOKENS, name="case_memory_agent",
                trace_view=lambda raw: {"input": user, "output": raw.model_dump()} if state.get("text_public") else {},
            )
            summary, model, usage = validate_evidence(answer.output, cases), answer.model, answer.usage
            reason = f"Found {len(cases)} similar past cases and summarised them as evidence for the officer."
        except LLMUnavailable as exc:
            model, error = settings.llm_model, f"case_memory:{exc.code}"
            reason = f"Found {len(cases)} similar past cases, but the AI summary failed ({exc.code})."
    with SessionLocal() as db:
        write_audit(
            db, actor_type="AI_SYSTEM", actor_id="case_memory_agent", step="case_memory", ticket_id=ticket_id, model=model,
            action="evidence_failed" if error else "retrieved_cases", rule_id="R7_LLM_UNAVAILABLE" if error else None,
            affected_record=f"tickets/{ticket_id}", input_summary=redacted,
            retrieved_case_ids=[c["grievance_id"] for c in cases], reason=reason,
            output={"evidence": summary and summary.model_dump(),
                    "similarity": {c["grievance_id"]: c["similarity"] for c in cases}, **usage_field(usage)},
        )
        db.commit()
    result: GraphState = {"retrieved_cases": cases, "evidence_summary": summary and summary.model_dump()}
    if error:
        result["errors"] = [*state.get("errors", []), error]
    return result
