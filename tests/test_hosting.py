"""What the service needs in order to run on a public host."""
import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import web
from app.db.session import _create_engine
from app.notifications import email
from app.notifications.email import Delivery


@pytest.fixture
def brevo(monkeypatch):
    """Turns Brevo on. Returns the requests sent to it and the answer it gives."""
    requests = []
    answer = {"status": 201}

    def post(url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(answer["status"], json={"message": "Key not found"})

    monkeypatch.setattr(email, "BREVO_API_KEY", "test-brevo-key")
    monkeypatch.setattr(email, "EMAIL_FROM", "shop@example.com")
    monkeypatch.setattr(email.httpx, "post", post)
    return requests, answer


def test_reply_goes_out_through_brevo(brevo):
    requests, _ = brevo
    delivery = email.send_reply_email("asha@example.com", 7, "Your café order", "Hi")
    assert delivery == Delivery.SENT
    [(url, request)] = requests
    assert url == "https://api.brevo.com/v3/smtp/email"
    assert request["headers"] == {"api-key": "test-brevo-key"}
    message = json.loads(json.dumps(request["json"]))
    assert message["to"] == [{"email": "asha@example.com"}]
    assert message["sender"] == {"name": "VampGen Support", "email": "shop@example.com"}
    assert message["replyTo"] == {"email": "shop@example.com"}
    assert message["subject"] == "Your café order (Ref #7)"
    assert message["textContent"].startswith("Hi\n\n— VampGen Support")


def test_refused_email_is_reported_without_the_key(brevo, caplog):
    _, answer = brevo
    answer["status"] = 401
    assert email.send_reply_email("a@example.com", 7, "Hi", "Hi") == Delivery.FAILED
    assert "Key not found" in caplog.text and "test-brevo-key" not in caplog.text


def test_workspace_is_served_beside_the_api(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index.js").write_text("// app")
    (tmp_path / "index.html").write_text("<title>Workspace</title>")
    app = FastAPI()
    web.serve(app, tmp_path)
    browser = TestClient(app)
    for page in ("/", "/workspace", "/workspace/12", "/dashboard"):
        assert "Workspace" in browser.get(page).text
    assert browser.get("/assets/index.js").text == "// app"
    assert browser.get("/assets/../index.html").status_code == 404
    assert browser.get("/unknown").status_code == 404


def test_other_websites_cannot_use_the_chat(client):
    headers = {"Origin": "https://elsewhere.test", "Access-Control-Request-Method": "POST"}
    response = client.options("/chat", headers=headers)
    assert "access-control-allow-origin" not in response.headers


def test_visitors_behind_a_proxy_have_their_own_limits(client):
    def submit(address):
        headers = {"X-Test-Address": address}
        return client.post("/tickets", json={"text": "Help"}, headers=headers).status_code

    assert [submit("203.0.113.1") for _ in range(11)] == [200] * 10 + [429]
    assert submit("203.0.113.2") == 200


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_neon_connection_string_works_as_pasted(scheme):
    engine = _create_engine(f"{scheme}://me:pass@db.test/tickets?sslmode=require")
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.url.query["sslmode"] == "require"
