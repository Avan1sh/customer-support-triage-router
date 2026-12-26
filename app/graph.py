"""LangGraph triage workflow.

    START -> triage -----\\
    START -> escalation --> route -> persist -> END

Triage and escalation don't depend on each other, so they run in PARALLEL: the
customer waits for the slower of the two LLM calls, not for both in turn.
Drafting a reply is not part of the graph. Only agents see drafts, so it runs
after the customer has their answer (see app/observability/runner.py).

If the AI fails, the ticket is still saved, with default values and a summary
that asks an agent to sort it. Losing a customer's message is worse than that.
"""
from typing import TypedDict

from langgraph.graph import StateGraph, START, END

from app.db.repository import TicketRepository
from app.escalation import escalation_chain
from app.observability.logger import get_logger
from app.precedent import index_ticket
from app.rag import rag_triage_chain
from app.routing import route
from app.schemas import (
    Category,
    EscalationDecision,
    EscalationSeverity,
    Priority,
    RoutedTicket,
    TicketTriage,
)

_log = get_logger()


class TriageState(TypedDict, total=False):
    ticket: str                     # input
    customer_email: str | None      # input
    chat_id: str | None             # input, if the ticket comes from the chatbot
    conversation: list[dict] | None # input, same
    triage: TicketTriage            # set by triage_node
    escalation: EscalationDecision  # set by escalation_node
    routed: RoutedTicket            # set by route_node
    untriaged: bool                 # set by triage_node if the AI failed
    ticket_id: int                  # set by persist_node


_repo = TicketRepository()


def triage_node(state: TriageState) -> dict:
    try:
        return {"triage": rag_triage_chain.invoke({"ticket": state["ticket"]})}
    except Exception:
        _log.error("triage_unavailable", exc_info=True)
        return {
            "untriaged": True,
            "triage": TicketTriage(
                category=Category.COMPLAINT,  # goes to Customer Success, who can sort it
                priority=Priority.HIGH,
                summary=f"Needs sorting: {state['ticket'][:200]}",
                reasoning="The AI was unavailable, so the category and priority are "
                "defaults. Please set the right ones.",
            ),
        }


def escalation_node(state: TriageState) -> dict:
    # The chatbot writes tickets in neutral words, which hides anger and threats. So
    # judge what the customer wrote as well.
    said = [m["content"] for m in state.get("conversation") or [] if m["role"] == "user"]
    try:
        return {
            "escalation": escalation_chain.invoke(
                {"ticket": "\n".join([state["ticket"], *said])}
            )
        }
    except Exception:
        _log.error("escalation_unavailable", exc_info=True)
        return {
            "escalation": EscalationDecision(
                should_escalate=False,
                signals=[],
                severity=EscalationSeverity.LOW,
                reasoning="The AI was unavailable, so this was not checked.",
            )
        }


def route_node(state: TriageState) -> dict:
    return {"routed": route(state["triage"], state["escalation"].should_escalate)}


def persist_node(state: TriageState) -> dict:
    routed = state["routed"]
    saved = _repo.add(
        state["ticket"],
        routed,
        escalation=state["escalation"],
        customer_email=state.get("customer_email"),
        chat_id=state.get("chat_id"),
        conversation=state.get("conversation"),
    )
    if state.get("untriaged"):  # its category is a guess, so no precedent
        return {"ticket_id": saved.id}
    try:
        index_ticket(saved.id, state["ticket"])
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
