"""Instrumented entrypoint to the triage graph.

Wraps triage_graph.invoke() with the three observability pillars:
  - LATENCY: wall-clock time of the whole workflow
  - COST:    total LLM tokens across all calls in the graph (triage + escalation)
  - LOGS:    a structured success/failure event, incl. the REAL exception on failure

This is the function the API should call instead of the raw graph, so every
request is measured and every failure is captured (not swallowed).
"""
import time

from langchain_core.callbacks import get_usage_metadata_callback

from app.chat import ChatAnswer, answer
from app.db.repository import TicketRepository
from app.draft import draft_chain
from app.graph import triage_graph
from app.observability.logger import get_logger
from app.schemas import DraftReply

_log = get_logger()


def run_triage(
    text: str,
    customer_email: str | None = None,
    chat_id: str | None = None,
    conversation: list[dict] | None = None,
) -> dict:
    """Run the triage graph with latency + token logging. Returns the final state."""
    start = time.perf_counter()
    try:
        # The callback accumulates token usage across EVERY LLM call inside the
        # graph for the duration of this context - keyed by model name.
        with get_usage_metadata_callback() as cb:
            state = triage_graph.invoke(
                {
                    "ticket": text,
                    "customer_email": customer_email,
                    "chat_id": chat_id,
                    "conversation": conversation,
                }
            )
        usage = cb.usage_metadata
    except Exception:
        elapsed_ms = (time.perf_counter() - start) * 1000
        # Log the FULL exception server-side; the API turns this into a clean 502.
        _log.error(
            "triage_failed",
            extra={"fields": {
                "latency_ms": round(elapsed_ms, 1),
                "text_preview": text[:80],
            }},
            exc_info=True,  # attaches the traceback to the JSON log
        )
        raise

    elapsed_ms = (time.perf_counter() - start) * 1000
    total_tokens = sum(m.get("total_tokens", 0) for m in usage.values())

    _log.info(
        "triage_completed",
        extra={"fields": {
            "ticket_id": state.get("ticket_id"),
            "category": state["triage"].category.value,
            "priority": state["triage"].priority.value,
            "escalated": state["escalation"].should_escalate,
            "untriaged": state.get("untriaged", False),
            "latency_ms": round(elapsed_ms, 1),
            "total_tokens": total_tokens,
            "llm_calls_by_model": {k: v.get("total_tokens", 0) for k, v in usage.items()},
        }},
    )
    return state


def run_draft(ticket_id: int) -> DraftReply | None:
    """Draft a reply for an agent to review and save it on the ticket.

    Returns None if the ticket doesn't exist. Raises if the LLM call fails.
    """
    repo = TicketRepository()
    ticket = repo.get(ticket_id)
    if ticket is None:
        return None

    start = time.perf_counter()
    with get_usage_metadata_callback() as cb:
        draft = draft_chain.invoke(
            {
                "ticket_id": ticket.id,
                "ticket": ticket.text,
                "category": ticket.category,
                "priority": ticket.priority,
                "summary": ticket.summary,
            }
        )
    repo.save_draft(ticket_id, draft)
    _log.info(
        "draft_completed",
        extra={"fields": {
            "ticket_id": ticket_id,
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            "total_tokens": sum(
                m.get("total_tokens", 0) for m in cb.usage_metadata.values()
            ),
        }},
    )
    return draft


def run_draft_in_background(ticket_id: int) -> None:
    """run_draft() for a background task: log a failure instead of raising it.

    The ticket is safe either way, and an agent can ask for a draft again.
    """
    try:
        run_draft(ticket_id)
    except Exception:
        _log.error(
            "draft_failed", extra={"fields": {"ticket_id": ticket_id}}, exc_info=True
        )


def run_chat(conversation: list[tuple[str, str]]) -> ChatAnswer:
    """Answer a chat message. The log has the cost, not what the customer wrote."""
    start = time.perf_counter()
    try:
        with get_usage_metadata_callback() as cb:
            reply = answer(conversation)
    except Exception:
        _log.error("chat_failed", exc_info=True)
        raise
    _log.info(
        "chat_completed",
        extra={"fields": {
            "messages": len(conversation),
            "asking_for": reply.asking_for,
            "ticket_ready": reply.ticket is not None,
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            "total_tokens": sum(
                m.get("total_tokens", 0) for m in cb.usage_metadata.values()
            ),
        }},
    )
    return reply
