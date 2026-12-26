"""Shared fixtures. No test calls an LLM, sends an email or uses the network."""
import os
import tempfile
from pathlib import Path

# Set before any app import, because the app reads these when it is imported.
# Real environment variables also win over a developer's .env file.
_tmp = Path(tempfile.mkdtemp(prefix="triage-tests-"))
os.environ.update(
    GROQ_API_KEY="test-key",
    GROQ_MODEL="openai/gpt-oss-120b",
    DATABASE_URL=f"sqlite:///{_tmp / 'test.db'}",
    CHROMA_DIR=str(_tmp / "chroma"),
    SMTP_PASSWORD="",
    COOKIE_SECURE="false",
    STORE_NAME="VampGen",
    KNOWLEDGE_FILE="data/knowledge/vampgen.md",
    STORE_PRODUCTS_URL="https://store.test/api/products",
    LANGSMITH_TRACING="false",
)

import pytest
from fastapi.testclient import TestClient
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.runnables import RunnableLambda

from app import vector_store
from app.schemas import (
    Category,
    DraftReply,
    EscalationDecision,
    EscalationSeverity,
    EscalationSignal,
    Priority,
    ReplyTone,
    TicketTriage,
)

vector_store.get_embeddings = lambda: DeterministicFakeEmbedding(size=16)

from app import graph
from app.api.main import app
from app.api.rate_limit import chat_limit, ticket_limit
from app.api.routers import auth as auth_router
from app.auth import save_agent
from app.db.models import Base
from app.db.session import engine
from app.observability import runner

AGENT = {"email": "agent@example.com", "password": "correct-horse"}


@pytest.fixture(autouse=True)
def llm(monkeypatch):
    """Replace the three LLM chains. Change the returned dict to change answers."""
    answers = {
        "triage": TicketTriage(
            category=Category.BILLING,
            priority=Priority.HIGH,
            summary="Customer was charged twice.",
            reasoning="Money was lost.",
        ),
        "escalation": EscalationDecision(
            should_escalate=False,
            signals=[],
            severity=EscalationSeverity.LOW,
            reasoning="Calm tone.",
        ),
        "draft": DraftReply(
            subject="Your refund", body="We're looking into it.", tone=ReplyTone.NEUTRAL
        ),
    }

    def answer(name):
        def respond(_):
            if isinstance(answers[name], Exception):
                raise answers[name]
            return answers[name]

        return RunnableLambda(respond)

    monkeypatch.setattr(graph, "rag_triage_chain", answer("triage"))
    monkeypatch.setattr(graph, "escalation_chain", answer("escalation"))
    monkeypatch.setattr(runner, "draft_chain", answer("draft"))
    return answers


@pytest.fixture
def escalated(llm):
    llm["escalation"] = EscalationDecision(
        should_escalate=True,
        signals=[EscalationSignal.CHURN_RISK],
        severity=EscalationSeverity.HIGH,
        reasoning="Threatens to cancel.",
    )


@pytest.fixture
def client():
    """A customer's browser: not signed in, with an empty database behind it."""
    Base.metadata.drop_all(engine)
    vector_store.get_vector_store().reset_collection()
    auth_router._failures.clear()
    chat_limit.reset()
    ticket_limit.reset()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def agent(client):
    """A signed-in agent's browser."""
    save_agent(AGENT["email"], "Asha", AGENT["password"])
    assert client.post("/auth/login", json=AGENT).status_code == 200
    return client


@pytest.fixture
def submit(client):
    def _submit(text="I was charged twice.", email="customer@example.com") -> int:
        response = client.post("/tickets", json={"text": text, "email": email})
        assert response.status_code == 200, response.text
        return response.json()["ticket_id"]

    return _submit
