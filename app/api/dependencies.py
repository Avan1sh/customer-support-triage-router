"""FastAPI dependencies (the 'D' in dependency injection).

A dependency is a function FastAPI CALLS for you and injects the result into
a route. Benefits:
  - routes declare WHAT they need, not how to build it
  - one place to change construction (e.g. swap repo, inject a per-request session)
  - trivially overridable in tests:  app.dependency_overrides[get_ticket_repository] = fake
"""
from fastapi import Cookie, HTTPException

from app.auth import agent_for_token
from app.db.models import Agent
from app.db.repository import TicketRepository

SESSION_COOKIE = "agent_session"


def get_ticket_repository() -> TicketRepository:
    """Provide a repository instance to any route that asks for one.

    The repo is stateless (it opens its own short-lived session per call), so a
    fresh instance per request is cheap. The next-level pattern injects the DB
    *session* itself per request (yield + close) - same idea, finer scope.
    """
    return TicketRepository()


def current_agent(agent_session: str | None = Cookie(default=None)) -> Agent:
    """The signed-in agent, or 401. Every route that shows ticket data needs it.

    The parameter name is the cookie name, so it must match SESSION_COOKIE.
    """
    agent = agent_for_token(agent_session) if agent_session else None
    if agent is None:
        raise HTTPException(status_code=401, detail="Please sign in.")
    return agent
