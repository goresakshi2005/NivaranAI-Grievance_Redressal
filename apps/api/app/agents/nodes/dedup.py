"""Duplicate grouping (spec 8.6). Plain code. It links tickets to an incident and never closes, merges or hides one."""
from __future__ import annotations

import uuid

from sqlalchemy import select

from app.agents.state import GraphState
from app.db.models import Category, Incident, IncidentLink, Insight, Notification, Ticket
from app.db.session import SessionLocal
from app.services.audit import write_audit
from app.services.duplicates import find_candidates
from app.services.identity import mask_pii
from app.services.incidents import display_id, link, lock_category, refresh_incident

MAX_LOGGED_CANDIDATES = 5


def _new_incident(db, ticket: Ticket, category: Category) -> Incident:
    place = mask_pii(ticket.locality or ticket.taluka or "unknown place")
    incident = Incident(
        incident_id=uuid.uuid4(), category_id=category.category_id, taluka=ticket.taluka, locality=ticket.locality,
        title=f"{category.subcategory}: {place}", first_seen_at=ticket.created_at, last_seen_at=ticket.created_at,
        ticket_count=0, status="OPEN", confirmed_by_officer=False,
    )
    db.add(incident)
    db.flush()
    return incident


def _to_notify(db, incident: Incident, category: Category) -> list[str]:
    """Members not yet told. Citizens never learn of groups of sensitive tickets (spec 8.8)."""
    if category.sensitive or category.identity_hiding or incident.ticket_count < 2:
        return []
    told = select(Notification.ticket_id).where(Notification.template_id == "DUPLICATE_LINKED")
    return list(db.scalars(select(IncidentLink.ticket_id).where(
        IncidentLink.incident_id == incident.incident_id, IncidentLink.ticket_id.not_in(told)
    ).order_by(IncidentLink.ticket_id)))


def _repeat(db, ticket: Ticket, category: Category) -> str | None:
    """A ticket for the same problem that was closed not long ago. Officers are told; priority is not changed."""
    if ticket.repeat_of:
        return ticket.repeat_of
    earlier = next((c for c in find_candidates(
        db, ticket.embedding, taluka=ticket.taluka, locality=ticket.locality, at=ticket.created_at,
        category_id=category.category_id, exclude=ticket.ticket_id, closed=True,
    ) if c.matches), None)
    if earlier is None:
        return None
    ticket.repeat_of = earlier.ticket.ticket_id
    if not (category.sensitive or category.identity_hiding):  # a sensitive repeat is shown on the ticket only
        place = mask_pii(ticket.locality or ticket.taluka or "unknown place")
        db.add(Insight(
            kind="repeat_failure", made_by="AI_SYSTEM", score=earlier.similarity,
            scope={"category_id": category.category_id, "taluka": ticket.taluka, "locality": ticket.locality,
                   "ticket_ids": [earlier.ticket.ticket_id, ticket.ticket_id]},
            title=f"Reported again after closing: {category.subcategory}, {place}",
            body=f"{earlier.ticket.ticket_id} was closed and {ticket.ticket_id} now reports the same problem in the same place.",
        ))
    return ticket.repeat_of


def dedup(state: GraphState) -> GraphState:
    ticket_id, category_id = state["ticket_id"], state.get("category_id")
    with SessionLocal() as db:
        incident: Incident | None = None
        candidates, notify = [], []
        repeat_of: str | None = None
        own = db.get(Ticket, ticket_id)
        if own.incident_id:  # a disputed ticket keeps its group
            incident = refresh_incident(db, own.incident_id, reprioritise=True)
            action, reason = "already_linked", "The ticket already belongs to an incident."
        elif category_id is None:
            action, reason = "skipped", "Without a category the ticket cannot be compared with others."
        else:
            lock_category(db, category_id)
            ticket, category = db.get(Ticket, ticket_id), db.get(Category, category_id)
            candidates = find_candidates(
                db, ticket.embedding, taluka=ticket.taluka, locality=ticket.locality, at=ticket.created_at,
                category_id=category_id, exclude=ticket_id,
            )
            match = next((c for c in candidates if c.matches), None)
            if match:
                if match.ticket.incident_id:
                    incident = db.get(Incident, match.ticket.incident_id)
                else:
                    incident = _new_incident(db, match.ticket, category)
                    link(db, incident, match.ticket, None)
                link(db, incident, ticket, match.similarity)
                action = "linked"
                reason = (f"Looks like the same problem as {match.ticket.ticket_id} (similarity {match.similarity:.2f}, "
                          f"needed {match.threshold:.2f}). An officer can undo this.")
            elif state["draft"]["affected_scope"] != "individual":
                incident = _new_incident(db, ticket, category)
                link(db, incident, ticket, None)
                action, reason = "new_incident", "No similar open ticket nearby. Others are affected, so an incident was opened."
            else:
                action, reason = "no_match", "No similar open ticket nearby."
            if incident:
                refresh_incident(db, incident.incident_id, reprioritise=True)
                notify = _to_notify(db, incident, category)
            repeat_of = _repeat(db, ticket, category)
            if repeat_of:
                reason += f" The same problem was closed recently as {repeat_of}: the fix may not have held."
        logged = [{"ticket_id": c.ticket.ticket_id, "similarity": c.similarity, "needed": c.threshold}
                  for c in candidates[:MAX_LOGGED_CANDIDATES]]
        incident_id = str(incident.incident_id) if incident else None
        write_audit(
            db, actor_type="AI_SYSTEM", actor_id="dedup", step="dedup", action=action, ticket_id=ticket_id,
            affected_record=f"tickets/{ticket_id}", reason=reason,
            output={"candidates": logged, "incident": incident_id and display_id(incident_id), "repeat_of": repeat_of},
        )
        db.commit()
    return {"incident_id": incident_id, "duplicate_candidates": logged, "newly_linked": notify}
