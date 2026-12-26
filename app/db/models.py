"""SQLAlchemy ORM models - Python classes mapped to database tables.

ORM (Object-Relational Mapper): instead of writing raw SQL strings, we define
a Python class; SQLAlchemy translates it to a table and turns rows into objects.

All datetimes are stored in UTC.
"""
from datetime import datetime, timezone
from enum import Enum

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    """Current UTC time without tzinfo, which is how every DateTime is stored."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TicketStatus(str, Enum):
    OPEN = "Open"
    IN_PROGRESS = "In Progress"
    WAITING = "Waiting on Customer"
    RESOLVED = "Resolved"


class Base(DeclarativeBase):
    """Parent for all ORM models. SQLAlchemy collects table definitions here."""


class Ticket(Base):
    __tablename__ = "tickets"  # the actual table name in the database

    # Mapped[...] declares the Python type; mapped_column(...) the SQL column.
    id: Mapped[int] = mapped_column(primary_key=True)  # auto-incrementing PK
    text: Mapped[str] = mapped_column(Text)            # the raw ticket body
    category: Mapped[str] = mapped_column(String(50))
    priority: Mapped[str] = mapped_column(String(20))
    summary: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)
    assigned_team: Mapped[str] = mapped_column(String(80))
    sla_hours: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(
        String(20), default=TicketStatus.OPEN.value, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    # Columns below were added after the first release. They must stay nullable,
    # because init_db() adds them to databases that already hold tickets.
    customer_email: Mapped[str | None] = mapped_column(String(320))
    escalated: Mapped[bool | None] = mapped_column(Boolean, default=False)
    escalation_severity: Mapped[str | None] = mapped_column(String(20))
    escalation_signals: Mapped[list[str] | None] = mapped_column(JSON)
    escalation_reasoning: Mapped[str | None] = mapped_column(Text)
    draft_subject: Mapped[str | None] = mapped_column(Text)
    draft_body: Mapped[str | None] = mapped_column(Text)
    assignee: Mapped[str | None] = mapped_column(String(320))
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    first_reply_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The browser makes up one id per chat. It is unique, so sending the same chat
    # twice can't create two tickets.
    chat_id: Mapped[str | None] = mapped_column(String(36), index=True, unique=True)
    conversation: Mapped[list[dict] | None] = mapped_column(JSON)

    def __repr__(self) -> str:
        return f"<Ticket #{self.id} {self.category}/{self.priority} {self.status}>"


class TicketEmbedding(Base):
    """What a ticket means, as a vector, to find similar ones. See app/precedent.py."""

    __tablename__ = "ticket_embeddings"

    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), primary_key=True)
    embedding: Mapped[list[float]] = mapped_column(Vector(384))  # MiniLM's size


class TicketEvent(Base):
    """One entry in a ticket's history: a change an agent made, or a reply."""

    __tablename__ = "ticket_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    actor: Mapped[str] = mapped_column(String(320))  # the agent's email
    kind: Mapped[str] = mapped_column(String(20))    # "change" or "reply"
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Agent(Base):
    """A support agent who can sign in to the workspace."""

    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(200))


class AgentSession(Base):
    """A signed-in browser. Only a hash is stored, so a leaked DB can't sign in."""

    __tablename__ = "agent_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
