"""Agent accounts and sign-in sessions, using only the standard library."""
import hashlib
import hmac
import os
import secrets
from datetime import timedelta

from sqlalchemy import delete, select

from app.db.models import Agent, AgentSession, utcnow
from app.db.session import SessionLocal

SESSION_LIFETIME = timedelta(hours=12)
MIN_PASSWORD_LENGTH = 10


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, digest = (bytes.fromhex(part) for part in stored.split(":"))
    return hmac.compare_digest(_scrypt(password, salt), digest)


# Checked when the email is unknown, so that takes as long as a wrong password
# and doesn't reveal which emails have accounts.
_NO_AGENT_HASH = hash_password(secrets.token_hex())


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def save_agent(email: str, name: str, password: str) -> bool:
    """Create an agent, or reset an existing one. Returns True if created."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    email = email.strip().lower()
    with SessionLocal() as session:
        agent = session.scalar(select(Agent).where(Agent.email == email))
        created = agent is None
        if created:
            agent = Agent(email=email)
            session.add(agent)
        else:  # a new password signs the agent out everywhere
            session.execute(
                delete(AgentSession).where(AgentSession.agent_id == agent.id)
            )
        agent.name = name
        agent.password_hash = hash_password(password)
        session.commit()
        return created


def create_first_agent() -> None:
    """Add the agent named in the environment, if there are no agents yet.

    Free hosting often has no shell to run scripts/create_agent.py in.
    """
    email = os.getenv("FIRST_AGENT_EMAIL")
    password = os.getenv("FIRST_AGENT_PASSWORD")
    if email and password and not list_agents():
        save_agent(email, os.getenv("FIRST_AGENT_NAME", "Support"), password)


def sign_in(email: str, password: str) -> tuple[Agent, str] | None:
    """Check the password and open a session. Returns the agent and its token."""
    with SessionLocal() as session:
        agent = session.scalar(select(Agent).where(Agent.email == email.lower()))
        valid = verify_password(
            password, agent.password_hash if agent else _NO_AGENT_HASH
        )
        if agent is None or not valid:
            return None
        token = secrets.token_urlsafe(32)
        session.execute(delete(AgentSession).where(AgentSession.expires_at < utcnow()))
        session.add(
            AgentSession(
                token_hash=_token_hash(token),
                agent_id=agent.id,
                expires_at=utcnow() + SESSION_LIFETIME,
            )
        )
        session.commit()
        return agent, token


def agent_for_token(token: str) -> Agent | None:
    with SessionLocal() as session:
        return session.scalar(
            select(Agent)
            .join(AgentSession, AgentSession.agent_id == Agent.id)
            .where(
                AgentSession.token_hash == _token_hash(token),
                AgentSession.expires_at > utcnow(),
            )
        )


def sign_out(token: str) -> None:
    with SessionLocal() as session:
        session.execute(
            delete(AgentSession).where(AgentSession.token_hash == _token_hash(token))
        )
        session.commit()


def list_agents() -> list[Agent]:
    with SessionLocal() as session:
        return list(session.scalars(select(Agent).order_by(Agent.name)))
