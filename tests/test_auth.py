import pytest

from app.auth import create_first_agent, list_agents, save_agent
from tests.conftest import AGENT


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/tickets"),
        ("GET", "/tickets/1"),
        ("GET", "/tickets/teams"),
        ("PATCH", "/tickets/1"),
        ("POST", "/tickets/1/draft"),
        ("POST", "/tickets/1/reply"),
        ("GET", "/analytics"),
        ("GET", "/auth/me"),
        ("GET", "/auth/agents"),
    ],
)
def test_ticket_data_needs_sign_in(client, submit, method, path):
    submit()
    body = {"subject": "Hi", "body": "Hi"} if path.endswith("reply") else {}
    assert client.request(method, path, json=body).status_code == 401


def test_sign_in_and_out(agent):
    assert agent.get("/auth/me").json() == {"email": AGENT["email"], "name": "Asha"}
    token = agent.cookies["agent_session"]
    assert agent.post("/auth/logout").status_code == 204
    # The session itself has ended, not only this browser's copy of the cookie.
    agent.cookies.set("agent_session", token)
    assert agent.get("/auth/me").status_code == 401


def test_new_password_ends_old_sessions(agent):
    save_agent(AGENT["email"], "Asha", "a-new-password")
    assert agent.get("/auth/me").status_code == 401


def test_repeated_failures_are_blocked(client):
    save_agent(AGENT["email"], "Asha", AGENT["password"])
    wrong = {**AGENT, "password": "wrong"}
    assert [client.post("/auth/login", json=wrong).status_code for _ in range(6)] == [
        401, 401, 401, 401, 401, 429,
    ]
    assert client.post("/auth/login", json=AGENT).status_code == 429


def test_first_agent_comes_from_the_environment(client, monkeypatch):
    monkeypatch.setenv("FIRST_AGENT_EMAIL", AGENT["email"])
    monkeypatch.setenv("FIRST_AGENT_PASSWORD", AGENT["password"])
    create_first_agent()
    assert client.post("/auth/login", json=AGENT).status_code == 200

    # Later starts change nothing, so a new password chosen since then stays.
    monkeypatch.setenv("FIRST_AGENT_EMAIL", "second@example.com")
    create_first_agent()
    assert [a.email for a in list_agents()] == [AGENT["email"]]
