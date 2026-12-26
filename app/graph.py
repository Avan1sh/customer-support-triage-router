"""LangGraph triage workflow.

    START -> triage -----\\
    START -> escalation --> route -> persist -> END

Triage and escalation don't depend on each other, so they run in PARALLEL: the
customer waits for the slower of the two LLM calls, not for both in turn.
Drafting a reply is not part of the graph. Only agents see drafts, so it runs
after the customer has their answer (see app/observability/runner.py).
"""
from typing import TypedDict

from langgraph.graph import StateGraph, START, END

from app.db.repository import TicketRepository
from app.escalation import escalation_chain
from app.observability.logger import get_logger
from app.rag import rag_triage_chain
from app.routing import route
from app.schemas import TicketTriage, RoutedTicket, EscalationDecision
from app.vector_store import add_tickets

_log = get_logger()


class TriageState(TypedDict, total=False):
    ticket: str                     # input
    customer_email: str | None      # input
    triage: TicketTriage            # set by triage_node
    escalation: EscalationDecision  # set by escalation_node
    routed: RoutedTicket            # set by route_node
    ticket_id: int                  # set by persist_node


_repo = TicketRepository()


def triage_node(state: TriageState) -> dict:
    return {"triage": rag_triage_chain.invoke({"ticket": state["ticket"]})}


def escalation_node(state: TriageState) -> dict:
    return {"escalation": escalation_chain.invoke({"ticket": state["ticket"]})}


def route_node(state: TriageState) -> dict:
    return {"routed": route(state["triage"], state["escalation"].should_escalate)}


def persist_node(state: TriageState) -> dict:
    routed = state["routed"]
    saved = _repo.add(
        state["ticket"],
        routed,
        escalation=state["escalation"],
        customer_email=state.get("customer_email"),
    )
    try:
        add_tickets(
            [state["ticket"]],
            [{"category": routed.category.value, "ticket_id": saved.id}],
        )
    except Exception:
        # The ticket is already saved. Failing here would make the customer
        # retry and create a duplicate, only because it can't serve as precedent.
        _log.error(
            "index_failed", extra={"fields": {"ticket_id": saved.id}}, exc_info=True
        )
    return {"ticket_id": saved.id}


def build_graph():
    g = StateGraph(TriageState)
    g.add_node("triage", triage_node)
    g.add_node("escalation", escalation_node)
    g.add_node("route", route_node)
    g.add_node("persist", persist_node)

    g.add_edge(START, "triage")
    g.add_edge(START, "escalation")
    g.add_edge(["triage", "escalation"], "route")  # waits for BOTH
    g.add_edge("route", "persist")
    g.add_edge("persist", END)
    return g.compile()


triage_graph = build_graph()
