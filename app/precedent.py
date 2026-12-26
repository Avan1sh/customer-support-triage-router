"""Similar past tickets, given to the AI as precedent so its answers stay consistent.

Each ticket's embedding is stored in the same database as the ticket. That leaves
one store to host and back up, and a category that an agent corrects counts at once.

The search compares the new ticket with every stored one. That is quick for tens of
thousands of tickets; beyond that, add an HNSW index and order by pgvector's `<=>`.
"""
from functools import lru_cache
from typing import NamedTuple

from sqlalchemy import func, literal, select

from app.db.models import Ticket, TicketEmbedding
from app.db.session import SessionLocal
from app.embeddings import get_embeddings


class SimilarTicket(NamedTuple):
    category: str
    text: str


@lru_cache(maxsize=16)  # triage, indexing and drafting all embed the same ticket
def _embed(text: str) -> list[float]:
    return get_embeddings().embed_query(text)


def index_ticket(ticket_id: int, text: str) -> None:
    """Make a saved ticket available as precedent. Does nothing if it already is."""
    with SessionLocal() as session:
        if session.get(TicketEmbedding, ticket_id) is None:
            session.add(TicketEmbedding(ticket_id=ticket_id, embedding=_embed(text)))
            session.commit()


def similar_tickets(
    text: str, k: int = 3, exclude_id: int | None = None
) -> list[SimilarTicket]:
    """The k most similar past tickets, closest first."""
    distance = func.cosine_distance(
        TicketEmbedding.embedding, literal(_embed(text), TicketEmbedding.embedding.type)
    )
    stmt = (
        select(Ticket.category, Ticket.text)
        .join(TicketEmbedding, TicketEmbedding.ticket_id == Ticket.id)
        .order_by(distance)
        .limit(k)
    )
    if exclude_id is not None:
        stmt = stmt.where(Ticket.id != exclude_id)
    with SessionLocal() as session:
        return [SimilarTicket(*row) for row in session.execute(stmt)]
