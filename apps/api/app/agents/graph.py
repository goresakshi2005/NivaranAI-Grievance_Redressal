"""LangGraph orchestrator (spec 9.2), one run per ticket. Edges are unconditional; the lanes split inside
`decide_and_act`. No checkpointers or interrupts (spec 4.2)."""
from __future__ import annotations

import logging
from collections.abc import Callable
from functools import wraps

from langgraph.graph import END, START, StateGraph

from app.agents.nodes.case_memory import case_memory
from app.agents.nodes.classify import classify
from app.agents.nodes.decide_and_act import decide_and_act
from app.agents.nodes.dedup import dedup
from app.agents.nodes.policy_gate import policy_gate
from app.agents.state import GraphState
from app.agents.trace_view import NODE_TYPES, node_input, node_output
from app.db.models import Ticket
from app.db.session import SessionLocal
from app.observability import flush, label_trace, observe, trace, trace_id_for, trace_url
from app.services.incidents import display_id

log = logging.getLogger(__name__)

Node = Callable[[GraphState], GraphState]


def guarded(node: Node) -> Node:
    """A crashing node must not stop the run: later nodes see the error and send the ticket to a human (R7)."""

    @wraps(node)
    def run(state: GraphState) -> GraphState:
        name = node.__name__
        try:
            with observe(name, NODE_TYPES.get(name, "span")) as span:
                # Filled in safely: a mistake in the trace view must not fail the step.
                span.update_from(input=lambda: node_input(name, state))
                result = node(state)
                span.update_from(output=lambda: node_output(name, {**state, **result}))
                if len(result.get("errors", [])) > len(state.get("errors", [])):
                    span.failed(result["errors"][-1])
                return result
        except Exception as exc:  # noqa: BLE001
            # Type only: the message may quote the complaint.
            log.error("node %s failed for %s: %s", node.__name__, state.get("ticket_id"), type(exc).__name__)
            return {"errors": [*state.get("errors", []), f"{node.__name__}:{type(exc).__name__}"]}

    return run


def build_graph(nodes: tuple[Node, ...] = (classify, policy_gate, case_memory, dedup, decide_and_act)):
    graph = StateGraph(GraphState)
    previous = START
    for node in nodes:
        graph.add_node(node.__name__, guarded(node))
        graph.add_edge(previous, node.__name__)
        previous = node.__name__
    graph.add_edge(previous, END)
    return graph.compile()


GRAPH = build_graph()


def run_ticket(ticket_id: str, trace_seed: str | None = None, category_id: str | None = None) -> GraphState:
    """Background task started when the citizen confirms. A new ticket is already `human` / SUBMITTED, so even a
    crash here leaves it visible in the officer queue. `trace_seed` is the intake session, so that the chat and this
    run share one trace. `category_id` is set when an officer already chose it."""
    seed = trace_seed or ticket_id
    with SessionLocal() as db:
        ticket = db.get(Ticket, ticket_id)
        draft, language = ticket.draft, ticket.language
    with trace(seed, "ticket-run", session_id=ticket_id, input={"ticket_id": ticket_id, "language": language}) as root:
        if trace_id := trace_id_for(seed):
            url = trace_url(trace_id)
            with SessionLocal() as db:  # stored first, so the work order can already carry the link
                ticket = db.get(Ticket, ticket_id)
                ticket.langfuse_trace_id, ticket.langfuse_trace_url = trace_id, url
                db.commit()
        start: GraphState = {"ticket_id": ticket_id, "entry": "new", "draft": draft, "errors": []}
        if category_id:
            start["category_id"] = category_id
        state = GRAPH.invoke(start)
        with SessionLocal() as db:
            ticket = db.get(Ticket, ticket_id)
            rules, incident = ticket.gate_rule_ids, ticket.incident_id
            root.update(output={
                "status": ticket.status, "route": ticket.route, "rules": rules, "priority": ticket.priority_label,
                "department_id": ticket.department_id,
            })
            label_trace(
                tags=[f"route:{ticket.route}", f"rule:{rules[0]}", f"lang:{language}", "entry:new"],
                metadata={
                    "category_id": ticket.category_id, "department_id": ticket.department_id,
                    "priority": ticket.priority_label, "incident": incident and display_id(incident),
                },
            )
    flush()
    log.info("ticket %s: route=%s rules=%s errors=%s", ticket_id, state.get("route"), rules, state["errors"])
    return state
