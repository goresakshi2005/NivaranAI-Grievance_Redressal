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
from app.db.models import Ticket
from app.db.session import SessionLocal

log = logging.getLogger(__name__)

Node = Callable[[GraphState], GraphState]


def guarded(node: Node) -> Node:
    """A crashing node must not stop the run: later nodes see the error and send the ticket to a human (R7)."""

    @wraps(node)
    def run(state: GraphState) -> GraphState:
        try:
            return node(state)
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


def run_ticket(ticket_id: str) -> GraphState:
    """Background task started when the citizen confirms. A new ticket is already `human` / SUBMITTED, so even a
    crash here leaves it visible in the officer queue."""
    with SessionLocal() as db:
        draft = db.get(Ticket, ticket_id).draft
    state = GRAPH.invoke({"ticket_id": ticket_id, "entry": "new", "draft": draft, "errors": []})
    log.info("ticket %s: route=%s rules=%s errors=%s", ticket_id, state.get("route"), state.get("gate_rule_ids"), state["errors"])
    return state
