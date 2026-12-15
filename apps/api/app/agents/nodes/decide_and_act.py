"""Final node (spec 9.5): priority, then act according to the lane. M4 adds the automatic lane's tools."""
from __future__ import annotations

from app.agents.nodes.policy_gate import RULES
from app.agents.state import GraphState
from app.db.models import Category, Ticket
from app.db.session import SessionLocal
from app.services.audit import write_audit
from app.services.priority import priority
from app.services.status import set_status


def decide_and_act(state: GraphState) -> GraphState:
    with SessionLocal() as db:
        ticket = db.get(Ticket, state["ticket_id"])
        # If the gate itself failed there is no route: that can only mean a human.
        route = state.get("route", "human")
        rules = state.get("gate_rule_ids") or ["R7_LLM_UNAVAILABLE"]
        if route == "human" and ticket.route != "human":
            ticket.route = "human"
        if not state.get("gate_rule_ids"):
            ticket.gate_rule_ids = list(dict.fromkeys([*ticket.gate_rule_ids, *rules]))
        category = db.get(Category, ticket.category_id) if ticket.category_id else None
        score, label = priority(
            category.default_priority if category else None, ticket.urgency, state["draft"]["affected_scope"]
        )
        ticket.priority_score, ticket.priority_label = score, label

        actions: list[str] = []
        if route == "human":
            set_status(
                db, ticket.ticket_id, "UNDER_REVIEW", actor_type="AI_SYSTEM", actor_id="decide_and_act",
                rule_id=rules[0], reason=RULES[rules[0]],
            )
            actions.append("update_status:UNDER_REVIEW")
            reason = f"Sent to an officer. {RULES[rules[0]]}"
        else:
            reason = f"Approved for the automatic lane. {RULES[rules[0]]} No department has been contacted yet."
        write_audit(
            db, actor_type="AI_SYSTEM", actor_id="decide_and_act", step="decide", action=f"decided_{route}",
            ticket_id=ticket.ticket_id, affected_record=f"tickets/{ticket.ticket_id}", rule_id=rules[0],
            output={"route": route, "priority": label, "priority_score": score, "actions_taken": actions}, reason=reason,
        )
        db.commit()
    return {"priority_score": score, "priority_label": label, "actions_taken": actions, "decision_reason": reason}
