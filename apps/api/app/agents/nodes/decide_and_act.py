"""Final node (spec 9.5): priority, then act according to the lane."""
from __future__ import annotations

from app.agents.nodes.policy_gate import RULES
from app.agents.state import GraphState
from app.db.models import Category, Ticket
from app.db.session import SessionLocal
from app.services.audit import write_audit
from app.services.priority import priority
from app.tools.registry import Actor, run_assignment, safely_notify, update_status


def decide_and_act(state: GraphState) -> GraphState:
    ticket_id = state["ticket_id"]
    # If the gate itself failed there is no route: that can only mean a human.
    route = state.get("route", "human")
    rules = state.get("gate_rule_ids") or ["R7_LLM_UNAVAILABLE"]
    with SessionLocal() as db:
        ticket = db.get(Ticket, ticket_id)
        if route == "human":
            ticket.route = "human"
        if not state.get("gate_rule_ids"):
            ticket.gate_rule_ids = list(dict.fromkeys([*ticket.gate_rule_ids, *rules]))
        category = db.get(Category, ticket.category_id) if ticket.category_id else None
        score, label = priority(
            category.default_priority if category else None, ticket.urgency, state["draft"]["affected_scope"]
        )
        ticket.priority_score, ticket.priority_label = score, label
        db.commit()

    actor = Actor("AI_SYSTEM", "decide_and_act")
    why = RULES[rules[0]]
    if route == "auto":
        result = run_assignment(ticket_id, state["department_id"], actor, why, assignee=state["assignee"])
        actions = result["actions"]
        if result["ok"]:
            reason = f"Assigned automatically and sent a work order. {why}"
        else:
            route, reason = "human", f"The step {result['failed']} failed, so the ticket was sent to an officer."
    else:
        # No webhook and no assignment in the human lane.
        update_status(ticket_id, "UNDER_REVIEW", actor, why, rule_id=rules[0])
        actions, reason = ["update_status"], f"Sent to an officer. {why}"
    if route == "human" and safely_notify(ticket_id, "TICKET_RECEIVED_UNDER_REVIEW", actor):
        actions.append("notify_citizen")

    with SessionLocal() as db:
        write_audit(
            db, actor_type=actor.type, actor_id=actor.id, step="decide", action=f"decided_{route}", ticket_id=ticket_id,
            affected_record=f"tickets/{ticket_id}", rule_id=rules[0], reason=reason,
            output={"route": route, "priority": label, "priority_score": score, "actions_taken": actions},
        )
        db.commit()
    return {
        "route": route, "priority_score": score, "priority_label": label, "actions_taken": actions,
        "decision_reason": reason,
    }
