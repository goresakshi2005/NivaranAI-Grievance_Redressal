"""Citizen registration and intake chat, typed or spoken (spec 11.2, 15)."""
from __future__ import annotations

import datetime as dt
import logging
import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.agents.graph import run_ticket
from app.agents.nodes.intake import citizen_text, intake_normalise, match_taluka
from app.agents.schemas import IntakeDraft, Language, StoredDraft, Urgency
from app.config import settings
from app.db.models import AuditLog, Citizen, History, IntakeSession, StatusHistory, Ticket
from app.db.session import get_db
from app.observability import trace, trace_id_for
from app.services import stt
from app.services.llm import usage_field
from app.services.ratelimit import check as check_rate
from app.services.audit import write_audit
from app.services.duplicates import find_candidates
from app.services.embeddings import embed_text
from app.services.places import known_localities
from app.services.priority import priority
from app.services.status import next_ticket_id

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["intake"])

# Draft fields that may go to the audit log. Free text in the citizen's words never does.
AUDIT_FIELDS = {
    "language", "category_guess", "taluka", "urgency", "affected_scope", "sentiment", "risk_signals",
    "injection_suspected", "missing_fields", "needs_clarification",
}


class CitizenIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=200)
    preferred_language: Language = "en"


class SessionIn(BaseModel):
    language: Language | None = None


class MessageIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000)
    input_mode: Literal["text", "voice"] = "text"  # "voice" when the citizen sends a transcript they checked


class DraftEdits(BaseModel):
    """The description is not editable here: changing it must go back through the intake agent as a message,
    otherwise the English and redacted versions would no longer match it."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category_guess: str | None = Field(default=None, max_length=200)
    taluka: str | None = None
    locality: str | None = Field(default=None, max_length=200)
    urgency: Urgency | None = None
    language: Language | None = None


class ConfirmIn(BaseModel):
    draft_edits: DraftEdits | None = None


def current_citizen(x_citizen_id: uuid.UUID = Header(), db: Session = Depends(get_db)) -> Citizen:
    citizen = db.get(Citizen, x_citizen_id)
    if citizen is None:
        raise HTTPException(401, "unknown citizen id")
    return citizen


def _session(db: Session, session_id: uuid.UUID, citizen: Citizen) -> IntakeSession:
    row = db.scalar(select(IntakeSession).where(IntakeSession.session_id == session_id).with_for_update())
    if row is None or row.citizen_id != citizen.citizen_id:
        raise HTTPException(404, "intake session not found")
    return row


def _talukas(db: Session) -> list[str]:
    return list(db.scalars(select(History.broad_location_taluka).distinct().order_by(History.broad_location_taluka)))


def _turn(role: str, message: str) -> dict:
    return {"role": role, "text": message, "ts": dt.datetime.now(dt.UTC).isoformat()}


@router.post("/citizens", status_code=201)
def create_citizen(body: CitizenIn, request: Request, db: Session = Depends(get_db)) -> dict:
    check_rate(f"citizens:{request.client.host if request.client else 'unknown'}", settings.RATE_LIMIT_CITIZENS_PER_HOUR, 3600)
    citizen = Citizen(citizen_id=uuid.uuid4(), **body.model_dump())
    db.add(citizen)
    db.commit()
    return {"citizen_id": str(citizen.citizen_id)}


@router.post("/intake/sessions", status_code=201)
def create_session(body: SessionIn, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> dict:
    row = IntakeSession(session_id=uuid.uuid4(), citizen_id=citizen.citizen_id, language=body.language, turns=[])
    db.add(row)
    db.commit()
    return {"session_id": str(row.session_id), "talukas": _talukas(db)}


def _similar(db: Session, draft: StoredDraft) -> list[dict]:
    """Open complaints that look like this draft. There is no category yet, so every ticket that is or might be
    sensitive is left out, and a draft with risk signals gets no comparison at all. Only a hint: never blocks filing."""
    if draft.llm_unavailable or draft.needs_clarification or draft.risk_signals:
        return []
    try:
        vector = embed_text(draft.description_en)
    except Exception as exc:  # noqa: BLE001
        log.warning("similar-complaints check skipped: %s", type(exc).__name__)
        return []
    found = find_candidates(
        db, vector, taluka=draft.taluka, locality=draft.locality, at=dt.datetime.now(dt.UTC), public_only=True
    )
    return [
        {"ticket_id": c.ticket.ticket_id, "locality": c.ticket.locality, "created_at": c.ticket.created_at.isoformat(),
         "status": c.ticket.status}
        for c in found if c.matches
    ]


@router.get("/intake/{session_id}/similar")
def similar(session_id: uuid.UUID, citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db)) -> list[dict]:
    row = _session(db, session_id, citizen)
    return _similar(db, StoredDraft(**row.draft)) if row.draft else []


async def message_input(request: Request) -> MessageIn | bytes:
    """JSON `{text}` or multipart `audio`: one endpoint takes both (spec 11.2)."""
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        try:
            return MessageIn.model_validate_json(await request.body())
        except ValidationError as exc:
            raise RequestValidationError(exc.errors(include_input=False, include_context=False)) from exc
    async with request.form(max_files=1, max_fields=1, max_part_size=stt.MAX_BYTES) as form:
        upload = form.get("audio")
        if not isinstance(upload, UploadFile):
            raise HTTPException(422, "send the recording as the file field 'audio'")
        audio = await upload.read(stt.MAX_BYTES + 1)
    if len(audio) > stt.MAX_BYTES:
        raise HTTPException(413, "the recording is too large")
    return audio


def _hear(audio: bytes, session_id: uuid.UUID, db: Session) -> stt.Transcript:
    audit = dict(actor_type="AI_SYSTEM", actor_id="speech_to_text", step="intake", affected_record=f"intake_sessions/{session_id}",
                 trace_id=trace_id_for(str(session_id)))
    try:
        heard = stt.transcribe(audio)
    except stt.BadAudio as exc:
        raise HTTPException(422, str(exc)) from exc
    except stt.STTUnavailable as exc:
        write_audit(db, **audit, action="transcription_failed", reason=f"Speech to text was not available ({exc.code}).")
        db.commit()
        raise HTTPException(503, "voice is not available right now, please type") from exc
    write_audit(db, **audit, action="transcribed", model=heard.model, confidence=heard.confidence,
                output={"needs_check": heard.needs_check}, reason="Turned the recording into text.")
    db.commit()
    return heard


MESSAGE_BODY = {"requestBody": {"required": True, "content": {
    "application/json": {"schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}},
    "multipart/form-data": {"schema": {"type": "object", "required": ["audio"], "properties": {
        "audio": {"type": "string", "format": "binary", "description": "webm, ogg, mp4 or wav, at most 30 seconds"}}}},
}}}


@router.post("/intake/{session_id}/message", openapi_extra=MESSAGE_BODY)
def post_message(
    session_id: uuid.UUID, message: MessageIn | bytes = Depends(message_input), citizen: Citizen = Depends(current_citizen),
    db: Session = Depends(get_db),
) -> dict:
    check_rate(f"messages:{citizen.citizen_id}", settings.RATE_LIMIT_MESSAGES_PER_MINUTE, 60)  # before any AI call is paid for
    if isinstance(message, bytes):
        row = db.get(IntakeSession, session_id)  # checked before paying for a transcription
        if row is None or row.citizen_id != citizen.citizen_id:
            raise HTTPException(404, "intake session not found")
        heard = _hear(message, session_id, db)
        if heard.needs_check:
            # "Did I hear this right?" The citizen corrects it and sends it as text; nothing is recorded yet.
            return {"transcript": heard.text, "needs_transcript_check": True}
        body = MessageIn(text=heard.text, input_mode="voice")
    else:
        body = message
    # The row lock also serialises two quick messages, so neither turn is lost.
    row = _session(db, session_id, citizen)
    if row.draft and row.draft.get("ticket_id"):
        raise HTTPException(409, "this complaint is already submitted")

    turns = [*row.turns, _turn("citizen", body.text) | {"mode": body.input_mode}]
    with trace(str(session_id), "intake", input={"message_number": sum(t["role"] == "citizen" for t in turns)}) as span:
        result = intake_normalise(turns, _talukas(db), row.language, (citizen.display_name,), known_localities(db))
        span.update(output={"needs_clarification": result.draft.needs_clarification, "error": result.error})
    draft = result.draft
    reply = draft.clarifying_question if draft.needs_clarification else draft.confirmation_summary
    row.turns = [*turns, _turn("assistant", reply)]
    row.draft = draft.model_dump()

    if result.error:
        outcome = {
            "action": "intake_failed", "rule_id": "R7_LLM_UNAVAILABLE",
            "reason": f"AI intake was not available ({result.error}); the complaint will go to a human officer.",
        }
    elif draft.needs_clarification:
        outcome = {"action": "asked_clarification", "reason": f"Missing details: {', '.join(draft.missing_fields)}."}
    else:
        outcome = {"action": "drafted", "reason": "Structured the complaint into a draft for the citizen to confirm."}
    write_audit(
        db, actor_type="AI_SYSTEM", actor_id="intake_agent", step="intake",
        model=result.model or settings.llm_model, input_summary=draft.description_redacted,
        output=draft.model_dump(include=AUDIT_FIELDS) | usage_field(result.usage), affected_record=f"intake_sessions/{session_id}",
        trace_id=trace_id_for(str(session_id)), **outcome,
    )
    db.commit()
    return {
        "transcript": body.text,
        "needs_transcript_check": False,
        "draft": draft.intake_draft().model_dump(),
        "needs_clarification": draft.needs_clarification,
        "clarifying_question": draft.clarifying_question,
        "similar_open_count": len(_similar(db, draft)),
        "llm_unavailable": draft.llm_unavailable,
    }


def _apply_edits(draft: StoredDraft, edits: DraftEdits | None, talukas: list[str]) -> list[str]:
    """Returns the names of the fields the citizen changed."""
    if edits is None:
        return []
    changes = edits.model_dump(exclude_unset=True)
    if changes.get("taluka"):
        changes["taluka"] = match_taluka(changes["taluka"], talukas)
        if changes["taluka"] is None:
            raise HTTPException(422, "unknown taluka")
    changed = []
    for field, value in changes.items():
        if field in ("taluka", "locality"):
            value = value or None
        elif value is None:
            continue
        if getattr(draft, field) != value:
            setattr(draft, field, value)
            changed.append(field)
    return changed


@router.post("/intake/{session_id}/confirm", status_code=201)
def confirm(
    session_id: uuid.UUID, body: ConfirmIn, background: BackgroundTasks,
    citizen: Citizen = Depends(current_citizen), db: Session = Depends(get_db),
) -> dict:
    row = _session(db, session_id, citizen)
    if not row.draft:
        raise HTTPException(409, "there is no draft to confirm yet")
    draft = StoredDraft(**row.draft)
    if draft.ticket_id:  # double tap on Confirm: return the same ticket, never file twice
        return {"ticket_id": draft.ticket_id, "status": db.get(Ticket, draft.ticket_id).status}
    if draft.needs_clarification:
        raise HTTPException(409, "the draft still needs details before it can be submitted")
    check_rate(f"tickets:{citizen.citizen_id}", settings.RATE_LIMIT_TICKETS_PER_DAY, 86400)

    edited = _apply_edits(draft, body.draft_edits, _talukas(db))
    ticket_id = next_ticket_id(db)
    final: IntakeDraft = draft.intake_draft()
    # Safe starting point: unclassified and waiting for a human until the graph has run the policy gate.
    rules = ["R0_NO_CATEGORY"] + (["R7_LLM_UNAVAILABLE"] if draft.llm_unavailable else [])
    score, label = priority(None, final.urgency, final.affected_scope)
    db.add(Ticket(
        ticket_id=ticket_id, citizen_id=citizen.citizen_id, language=final.language,
        input_mode="voice" if any(t.get("mode") == "voice" for t in row.turns) else "text",
        raw_input=citizen_text(row.turns), description_en=final.description_en,
        description_redacted=final.description_redacted, draft=final.model_dump(), category_id=None,
        route="human", gate_rule_ids=rules, status="SUBMITTED", priority_label=label, priority_score=score,
        sentiment=final.sentiment, urgency=final.urgency, taluka=final.taluka, locality=final.locality,
    ))
    db.flush()
    db.add(StatusHistory(
        ticket_id=ticket_id, from_status=None, to_status="SUBMITTED", actor_type="CITIZEN",
        actor_id=str(citizen.citizen_id), note="Draft confirmed by citizen",
    ))
    write_audit(
        db, actor_type="CITIZEN", actor_id=str(citizen.citizen_id), step="citizen:confirm", action="confirmed_draft",
        ticket_id=ticket_id, output={"edited_fields": edited}, affected_record=f"tickets/{ticket_id}",
        reason="Citizen confirmed the draft" + (f" after editing {', '.join(edited)}." if edited else "."),
    )
    # The intake rows were written before the ticket existed; attach them so its timeline is complete.
    db.execute(update(AuditLog).where(
        AuditLog.affected_record == f"intake_sessions/{session_id}", AuditLog.ticket_id.is_(None)
    ).values(ticket_id=ticket_id))
    draft.ticket_id = ticket_id
    row.draft = draft.model_dump()
    db.commit()
    background.add_task(run_ticket, ticket_id, str(session_id))
    return {"ticket_id": ticket_id, "status": "SUBMITTED"}
