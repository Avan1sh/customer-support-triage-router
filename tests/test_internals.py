import json
import threading

import httpx
from langchain_core.runnables import RunnableLambda
from langchain_groq import ChatGroq
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app import graph
from app import llm as llm_module
from app.config import GROQ_MODEL
from app.db import session as db_session
from app.db.models import Ticket
from app.draft import _build_inputs
from app.llm import structured_model
from app.precedent import SimilarTicket, similar_tickets
from app.schemas import EscalationDecision


def test_triage_and_escalation_run_in_parallel(client, llm, monkeypatch):
    both_running = threading.Barrier(2, timeout=5)  # breaks if they take turns

    def wait_then(result):
        def respond(_):
            both_running.wait()
            return result

        return RunnableLambda(respond)

    monkeypatch.setattr(graph, "rag_triage_chain", wait_then(llm["triage"]))
    monkeypatch.setattr(graph, "escalation_chain", wait_then(llm["escalation"]))
    assert client.post("/tickets", json={"text": "Help me"}).status_code == 200


def test_ticket_is_not_its_own_precedent(submit):
    submit("An older ticket")
    ticket_id = submit("My card was charged twice")
    inputs = {"ticket_id": ticket_id, "ticket": "My card was charged twice"}
    precedent = _build_inputs(inputs)["precedent"]
    assert "charged twice" not in precedent
    assert "An older ticket" in precedent


def test_closest_tickets_come_first(submit):
    for text in ("one", "two", "three", "four"):
        submit(text)
    closest = similar_tickets("three", k=2)
    assert len(closest) == 2
    assert closest[0] == SimilarTicket("Billing", "three")


def test_answers_follow_the_schema_or_are_asked_for_again(monkeypatch):
    decision = {
        "should_escalate": False, "signals": [], "severity": "Low", "reasoning": "Calm."
    }
    plain_text = {"error": {"code": "json_validate_failed", "failed_generation": "Hi!"}}
    message = {"role": "assistant", "content": json.dumps(decision)}
    answers = [
        httpx.Response(400, json=plain_text),
        httpx.Response(200, json={
            "id": "1", "object": "chat.completion", "created": 1, "model": GROQ_MODEL,
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        }),
    ]
    requests = []

    def groq(request):
        requests.append(json.loads(request.content))
        return answers.pop(0)

    client = httpx.Client(transport=httpx.MockTransport(groq))
    model = ChatGroq(model=GROQ_MODEL, http_client=client)
    monkeypatch.setattr(llm_module, "get_model", lambda *_: model)

    answer = structured_model(EscalationDecision).invoke("Is this customer upset?")
    assert answer == EscalationDecision(**decision)
    assert len(requests) == 2
    sent = requests[0]["response_format"]["json_schema"]
    assert sent["strict"] is True
    assert set(sent["schema"]["required"]) == set(sent["schema"]["properties"])


def test_database_from_the_first_release_is_upgraded(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE tickets (id INTEGER PRIMARY KEY, text TEXT NOT NULL, "
            "category VARCHAR(50) NOT NULL, priority VARCHAR(20) NOT NULL, "
            "summary TEXT NOT NULL, reasoning TEXT NOT NULL, "
            "assigned_team VARCHAR(80) NOT NULL, sla_hours INTEGER NOT NULL, "
            "status VARCHAR(20) NOT NULL, created_at DATETIME NOT NULL)"
        ))
        conn.execute(text(
            "INSERT INTO tickets VALUES (1, 'Old', 'Billing', 'High', 's', 'r', "
            "'Senior Escalation - Billing Team', 2, 'Open', '2026-06-01 10:00:00')"
        ))
    monkeypatch.setattr(db_session, "engine", engine)
    monkeypatch.setattr(
        db_session, "SessionLocal", sessionmaker(engine, expire_on_commit=False)
    )
    db_session.init_db()
    db_session.init_db()  # and running it again changes nothing

    with db_session.SessionLocal() as session:
        ticket = session.get(Ticket, 1)
    assert ticket.due_at.isoformat() == "2026-06-01T12:00:00"
    assert ticket.escalated is True
    assert {i["name"] for i in inspect(engine).get_indexes("tickets")} == {
        "ix_tickets_status", "ix_tickets_created_at", "ix_tickets_chat_id",
    }
