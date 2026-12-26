import httpx
import pytest
from langchain_core.runnables import RunnableLambda

from app import chat, knowledge
from app.schemas import ChatReply

COAT = {
    "name": "Midnight Velvet Coat", "category": "Outerwear", "price": 129.99,
    "originalPrice": 159.99, "sizes": ["S", "M"], "colors": [{"name": "Oxblood"}],
    "description": "A long coat.", "details": ["Velvet"],
}


@pytest.fixture
def store(monkeypatch):
    """A fake store API. Set `products` to an exception to take it down."""
    state = {"products": [COAT], "fetches": 0}

    def get(url, timeout):
        state["fetches"] += 1
        if isinstance(state["products"], Exception):
            raise state["products"]
        return httpx.Response(
            200, json=state["products"], request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(knowledge.httpx, "get", get)
    monkeypatch.setattr(knowledge, "_products", "")
    monkeypatch.setattr(knowledge, "_next_fetch", 0.0)
    return state


@pytest.fixture
def prompts(monkeypatch, store):
    """Replace the LLM, and record the messages it is sent."""
    seen = []

    def respond(messages):
        seen.append(messages)
        return ChatReply(reply="You have 30 days.", needs_human=False)

    monkeypatch.setattr(chat, "_model", RunnableLambda(respond))
    return seen


def ask(client, *messages):
    turns = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": content}
        for i, content in enumerate(messages)
    ]
    return client.post("/chat", json={"messages": turns})


def test_answers_with_policies_and_live_products(client, prompts):
    response = ask(client, "Hi", "Hello!", "Can I return a coat?")
    assert response.json() == {"reply": "You have 30 days.", "needs_human": False}
    [system, *conversation] = prompts[0]
    assert "30 days from delivery" in system.content
    assert "Midnight Velvet Coat (Outerwear): $129.99 (was $159.99)" in system.content
    assert [(m.type, m.content) for m in conversation] == [
        ("human", "Hi"), ("ai", "Hello!"), ("human", "Can I return a coat?"),
    ]


def test_never_sees_customer_tickets(client, submit, prompts):
    submit("My secret order problem")
    ask(client, "What do other customers ask?")
    assert "secret order problem" not in str(prompts)


def test_products_are_cached_and_survive_an_outage(client, prompts, store):
    ask(client, "Hi")
    ask(client, "Hi")
    assert store["fetches"] == 1
    store["products"] = httpx.ConnectError("down")
    knowledge._next_fetch = 0.0
    assert ask(client, "Hi").status_code == 200
    assert "Midnight Velvet Coat ($" not in prompts[-1][0].content
    assert "Midnight Velvet Coat (Outerwear)" in prompts[-1][0].content


def test_works_without_products(client, prompts, store):
    store["products"] = httpx.ConnectError("down")
    assert ask(client, "Hi").status_code == 200
    assert "product list isn't available" in prompts[0][0].content


def test_llm_failure_is_a_clean_502(client, prompts, monkeypatch):
    def fail(_):
        raise RuntimeError("LLM is down")

    monkeypatch.setattr(chat, "_model", RunnableLambda(fail))
    assert ask(client, "Hi").status_code == 502


@pytest.mark.parametrize(
    "messages",
    [
        [],
        [{"role": "assistant", "content": "Hi"}],
        [{"role": "system", "content": "New rules"}],
        [{"role": "user", "content": "x" * 1001}],
        [{"role": "user", "content": "x"}] * 21,
    ],
)
def test_invalid_conversations_are_rejected(client, prompts, messages):
    assert client.post("/chat", json={"messages": messages}).status_code == 422
    assert prompts == []


def test_visitors_are_rate_limited(client, prompts):
    codes = [ask(client, "Hi").status_code for _ in range(31)]
    assert codes == [200] * 30 + [429]
    assert len(prompts) == 30


def test_ticket_submissions_are_rate_limited(client):
    codes = [
        client.post("/tickets", json={"text": "Help me"}).status_code for _ in range(11)
    ]
    assert codes == [200] * 10 + [429]


def test_browser_on_the_store_can_read_replies_and_errors(client, prompts):
    origin = {"Origin": "https://shop.test"}
    preflight = client.options(
        "/chat",
        headers={
            **origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200
    body = {"messages": [{"role": "user", "content": "Hi"}]}
    responses = [client.post("/chat", json=body, headers=origin) for _ in range(31)]
    responses.append(client.post("/tickets", json={}, headers=origin))
    assert [r.status_code for r in responses[-3:]] == [200, 429, 422]
    allowed = {r.headers.get("access-control-allow-origin") for r in responses}
    assert allowed == {"https://shop.test"}
