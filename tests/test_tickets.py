from datetime import datetime, timedelta

import pytest

from app import graph
from app.api.routers import tickets as tickets_router
from app.notifications.email import Delivery
from app.precedent import similar_tickets
from app.schemas import Category, Priority
from tests.conftest import AGENT


@pytest.fixture
def outbox(monkeypatch):
    sent = []

    def send(to, ticket_id, subject, body):
        sent.append((to, ticket_id, subject, body))
        return Delivery.SENT

    monkeypatch.setattr(tickets_router, "send_reply_email", send)
    return sent


def test_customer_does_not_see_internal_judgments(client, escalated):
    body = client.post("/tickets", json={"text": "I'm cancelling!"}).json()
    assert body["escalated"] is True
    assert not body.keys() & {"reasoning", "escalation_signals", "draft_reply"}


def test_draft_is_saved_but_not_emailed(agent, submit, capsys):
    ticket = agent.get(f"/tickets/{submit()}").json()
    assert ticket["draft_body"] == "We're looking into it."
    assert ticket["customer_email"] == "customer@example.com"
    assert "We're looking into it." not in capsys.readouterr().out


def test_escalated_ticket_has_reasons_and_no_draft(agent, submit, escalated):
    ticket = agent.get(f"/tickets/{submit()}").json()
    assert ticket["escalation_signals"] == ["Churn risk"]
    assert ticket["assigned_team"] == "Senior Escalation - Billing Team"
    assert ticket["sla_hours"] == 2
    assert ticket["draft_body"] is None


def test_ticket_survives_a_failed_draft(agent, submit, llm):
    good_draft = llm["draft"]
    llm["draft"] = RuntimeError("LLM is down")
    ticket_id = submit()
    assert agent.get(f"/tickets/{ticket_id}").json()["draft_body"] is None
    assert agent.post(f"/tickets/{ticket_id}/draft").status_code == 502
    llm["draft"] = good_draft
    retried = agent.post(f"/tickets/{ticket_id}/draft").json()
    assert retried["draft_body"] == "We're looking into it."


def test_ticket_is_saved_when_the_ai_is_down(agent, submit, llm):
    llm["triage"] = llm["escalation"] = llm["draft"] = RuntimeError("LLM is down")
    ticket_id = submit("Where is my coat?")
    ticket = agent.get(f"/tickets/{ticket_id}").json()
    assert ticket["summary"] == "Needs sorting: Where is my coat?"
    assert (ticket["priority"], ticket["escalated"]) == ("High", False)

    # Its category is a guess, so it isn't precedent until an agent sets the real one.
    assert similar_tickets("Where is my coat?") == []
    agent.patch(f"/tickets/{ticket_id}", json={"category": "Technical"})
    assert similar_tickets("Where is my coat?") == [("Technical", "Where is my coat?")]


def test_unsaved_ticket_is_a_clean_502(client, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("Database is down")

    monkeypatch.setattr(graph._repo, "add", fail)
    assert client.post("/tickets", json={"text": "Help me"}).status_code == 502


def test_due_time_is_utc_and_matches_the_sla(agent, submit):
    ticket = agent.get(f"/tickets/{submit()}").json()
    created = datetime.fromisoformat(ticket["created_at"])
    assert created.utcoffset() == timedelta(0)
    assert datetime.fromisoformat(ticket["due_at"]) - created == timedelta(hours=4)


def test_new_priority_moves_team_and_due_time(agent, submit):
    ticket_id = submit()
    ticket = agent.patch(f"/tickets/{ticket_id}", json={"priority": "Critical"}).json()
    assert ticket["assigned_team"] == "Billing Team (Escalation)"
    assert ticket["sla_hours"] == 1
    due_in = datetime.fromisoformat(ticket["due_at"]) - datetime.fromisoformat(
        ticket["created_at"]
    )
    assert due_in == timedelta(hours=1)
    [event] = ticket["events"]
    assert event["actor"] == AGENT["email"]
    assert event["data"]["priority"] == {"from": "High", "to": "Critical"}


def test_team_an_agent_picked_is_kept(agent, submit):
    ticket_id = submit()
    agent.patch(f"/tickets/{ticket_id}", json={"assigned_team": "Product Team"})
    ticket = agent.patch(f"/tickets/{ticket_id}", json={"category": "Account"}).json()
    assert ticket["assigned_team"] == "Product Team"


def test_corrected_category_updates_the_precedent(agent, submit):
    agent.patch(f"/tickets/{submit('Help')}", json={"category": "Complaint"})
    assert similar_tickets("Help") == [("Complaint", "Help")]


def test_status_and_assignee(agent, submit):
    ticket_id = submit()
    url = f"/tickets/{ticket_id}"
    ticket = agent.patch(
        url, json={"status": "Resolved", "assignee": AGENT["email"]}
    ).json()
    assert ticket["resolved_at"] and ticket["assignee"] == AGENT["email"]
    ticket = agent.patch(url, json={"status": "Open", "assignee": None}).json()
    assert ticket["resolved_at"] is None and ticket["assignee"] is None


def test_unchanged_values_leave_no_history(agent, submit):
    ticket = agent.patch(f"/tickets/{submit()}", json={"status": "Open"}).json()
    assert ticket["events"] == []


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "Closed"},
        {"status": None},
        {"assigned_team": "Nobody"},
        {"assignee": "stranger@example.com"},
        {"id": 7},
    ],
)
def test_invalid_changes_are_rejected(agent, submit, changes):
    assert agent.patch(f"/tickets/{submit()}", json=changes).status_code == 422


def test_reply_is_sent_and_moves_the_ticket_on(agent, submit, outbox):
    ticket_id = submit()
    reply = {"subject": "Refund", "body": "It's on its way."}
    result = agent.post(f"/tickets/{ticket_id}/reply", json=reply).json()
    assert outbox == [
        ("customer@example.com", ticket_id, "Refund", "It's on its way.")
    ]
    assert result["delivery"] == "sent"
    assert result["ticket"]["status"] == "Waiting on Customer"
    assert result["ticket"]["first_reply_at"]


@pytest.mark.parametrize(
    "email, delivery",
    [("customer@example.com", "not_configured"), (None, "no_email")],
)
def test_undelivered_reply_does_not_count(agent, submit, email, delivery):
    ticket_id = submit(email=email)
    result = agent.post(
        f"/tickets/{ticket_id}/reply", json={"subject": "Hi", "body": "Hello"}
    ).json()
    assert result["delivery"] == delivery
    assert result["ticket"]["status"] == "Open"
    assert result["ticket"]["first_reply_at"] is None
    assert result["ticket"]["events"][0]["data"]["delivery"] == delivery


def test_subject_cannot_inject_headers(agent, submit):
    reply = {"subject": "Hi\nBcc: everyone@example.com", "body": "Hello"}
    response = agent.post(f"/tickets/{submit()}/reply", json=reply)
    assert response.status_code == 422


def test_filters_and_analytics(agent, submit, llm):
    billing = submit("Charged twice, 100% wrong")
    llm["triage"] = llm["triage"].model_copy(
        update={"category": Category.TECHNICAL, "priority": Priority.LOW}
    )
    technical = submit("App crashes")
    agent.patch(f"/tickets/{billing}", json={"status": "Resolved"})

    def ids(**params):
        return [t["id"] for t in agent.get("/tickets", params=params).json()]

    assert ids() == [technical, billing]
    assert ids(status="Open") == [technical]
    assert ids(priority="High") == [billing]
    assert ids(team="Technical Support") == [technical]
    assert ids(search="CRASHES") == [technical]
    assert ids(search="100%") == [billing]
    stats = agent.get("/analytics").json()
    assert (stats["total"], stats["escalated"]) == (2, 0)
    assert stats["by_status"] == {"Open": 1, "Resolved": 1}
