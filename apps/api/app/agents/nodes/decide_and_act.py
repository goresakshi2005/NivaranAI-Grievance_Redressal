"""Final node (spec 9.5): priority, then act according to the lane."""
from __future__ import annotations

from app.agents.nodes.policy_gate import RULES
from app.agents.state import GraphState
from app.db.models import Ticket
from app.db.session import SessionLocal
from app.services.audit import write_audit
from app.services.incidents import apply_priority
from app.tools.registry import Actor, run_assignment, safely_notify, update_status


def decide_and_act(state: GraphState) -> GraphState:
    ticket_id = state["ticket_id"]
    # If the gate itself failed there is no route: that can only mean a human.
    route = state.get("route", "human")
    rules = list(state.get("gate_rule_ids") or [])
    if state.get("errors") and "R7_LLM_UNAVAILABLE" not in rules:
        # Something failed, possibly after the gate ran (spec 4.3, 9.2): never act automatically on a partial result.
        rules = [r for r in rules if r != "R_AUTO_OK"] + ["R7_LLM_UNAVAILABLE"]
        rules.sort(key=list(RULES).index)
    if state.get("errors"):
        route = "human"
    with SessionLocal() as db:
        ticket = db.get(Ticket, ticket_id)
        if route == "human":
            ticket.route = "human"
        if rules != state.get("gate_rule_ids"):
            # Without a gate result, keep what was known when the ticket was created.
            known = [] if state.get("gate_rule_ids") else ticket.gate_rule_ids
            rules = sorted({*known, *rules}, key=list(RULES).index)
            ticket.gate_rule_ids = rules
        score, label = apply_priority(db, ticket)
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
    received = "TICKET_REOPENED" if state.get("entry") == "dispute" else "TICKET_RECEIVED_UNDER_REVIEW"
    if route == "human" and safely_notify(ticket_id, received, actor):
        actions.append("notify_citizen")

    for linked in state.get("newly_linked", []):
        safely_notify(linked, "DUPLICATE_LINKED", actor)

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
