from uuid import uuid4

import httpx
import pytest
from langchain_core.runnables import RunnableLambda

from app import chat, graph, knowledge
from app.db.repository import TicketRepository
from app.schemas import ChatTurn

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


def turn(reply="You have 30 days.", **details):
    """What the AI returns. Every detail that isn't given is null."""
    empty = dict.fromkeys(ChatTurn.model_fields) | {"wants_person": False}
    return ChatTurn(**(empty | details | {"reply": reply}))


@pytest.fixture
def turns():
    """The AI's next answers. The last one repeats."""
    return [turn()]


@pytest.fixture
def prompts(monkeypatch, store, turns):
    """Replace the LLM, and record the messages it is sent."""
    seen = []

    def respond(messages):
        seen.append(list(messages))
        return turns.pop(0) if len(turns) > 1 else turns[0]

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
    assert response.json() == {
        "reply": "You have 30 days.",
        "needs_human": False,
        "asking_for": None,
        "ticket": None,
    }
    [system, *conversation, answer_format] = prompts[0]
    assert "30 days from delivery" in system.content
    assert "Midnight Velvet Coat (Outerwear): $129.99 (was $159.99)" in system.content
    assert [(m.type, m.content) for m in conversation] == [
        ("human", "Hi"), ("ai", "Hello!"), ("human", "Can I return a coat?"),
    ]
    assert all(field in answer_format.content for field in ChatTurn.model_fields)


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


TORN = {
    "problem": "Order late, damaged, wrong or missing",
    "item": "Midnight Velvet Coat",
    "description": "It came with a torn sleeve.",
}
COMPLETE = {**TORN, "order_number": "VG-1A2B3C4D", "wanted": "A replacement"}


def test_asks_for_what_is_missing(client, prompts, turns):
    turns[:] = [turn("Which order was it?", **TORN, asking_for="order_number")]
    reply = ask(client, "My coat came with a torn sleeve").json()
    assert reply["asking_for"] == "order_number"
    assert reply["ticket"] is None and reply["needs_human"] is False
    assert len(prompts) == 1


def test_complete_details_become_a_ticket_to_check(client, agent, prompts, turns):
    turns[:] = [turn("Please check the summary below.", **COMPLETE)]
    reply = ask(
        client, "Torn sleeve, vg 1a2b3c4d", "What would you like?",
        "A new one. I'm at asha@example.com.",
    ).json()
    assert reply["needs_human"] is True  # so older chat windows show their form
    assert reply["ticket"] == {
        "text": "Problem: Order late, damaged, wrong or missing\n"
        "Order: VG-1A2B3C4D\n"
        "Item: Midnight Velvet Coat\n"
        "What happened: It came with a torn sleeve.\n"
        "Request: A replacement",
        "email": "asha@example.com",
    }
    assert agent.get("/tickets").json() == []  # nothing is saved until they send it


def test_made_up_order_number_is_dropped_and_asked_for(client, prompts, turns):
    turns[:] = [
        turn("All done!", **COMPLETE),
        turn("Which order was it?", **TORN, wanted="A new one", asking_for="order_number"),
    ]
    reply = ask(client, "My coat is torn, I want a replacement").json()
    assert (reply["reply"], reply["ticket"]) == ("Which order was it?", None)
    assert "hasn't given: order_number" in prompts[1][-1].content


def test_asks_for_what_the_team_needs_first(client, prompts, turns):
    charged_twice = {
        "problem": "Payment", "order_number": "VG-1A2B3C4D", "description": "Charged twice.",
    }
    turns[:] = [
        turn("Which item was it?", **charged_twice, asking_for="item"),
        turn("How much was it?", **charged_twice, asking_for="amount"),
    ]
    reply = ask(client, "I was charged twice for VG-1A2B3C4D").json()
    assert (reply["reply"], reply["asking_for"]) == ("How much was it?", "amount")
    assert "ask for amount" in prompts[1][-1].content


def test_customer_who_lacks_a_detail_can_still_send(client, prompts, turns):
    turns[:] = [turn(**{**COMPLETE, "order_number": "not given"})]
    ticket = ask(client, "Torn, and I lost the order number").json()["ticket"]
    assert "Order: not given" in ticket["text"]
    assert len(prompts) == 1


def test_never_a_dead_end(client, prompts, turns):
    # The AI says twice that it is done, although details are missing.
    turns[:] = [turn("All done!", **TORN)]
    assert ask(client, "My coat is torn").json()["ticket"] is not None
    assert len(prompts) == 2
    # The AI keeps asking until the chat is about to outgrow what is sent to it.
    turns[:] = [turn("And the size?", **COMPLETE, asking_for="item")]
    assert ask(client, *["VG-1A2B3C4D"] * 15).json()["ticket"] is None
    assert ask(client, *["VG-1A2B3C4D"] * 17).json()["ticket"] is not None


def test_no_more_than_four_questions_per_problem(client, prompts, turns):
    turns[:] = [turn("Which order was it?", **TORN, asking_for="order_number")]
    chat = ["My coat is torn", *["Which order was it?", "No idea"] * 4]
    assert ask(client, *chat[:7]).json()["ticket"] is None
    assert "enough questions" not in str(prompts[0])

    ticket = ask(client, *chat).json()["ticket"]
    assert "Order: not given" in ticket["text"]
    assert "enough questions" in str(prompts[1])
    assert len(prompts) == 2

    # The next problem in the same chat gets its own four questions.
    sent = "Thanks, our team has your message. Your ticket number is #42."
    assert ask(client, *chat, sent, "My boots are torn too").json()["ticket"] is None


def test_asking_for_a_person_is_enough(client, prompts, turns):
    turns[:] = [turn("Of course.", wants_person=True)]
    ticket = ask(client, "Let me talk to a human").json()["ticket"]
    assert ticket["text"] == "Asked to talk to a person\nMessages: Let me talk to a human"
    assert len(prompts) == 1


CHAT = [
    {"role": "user", "content": "My coat is torn. I'll sue you!"},
    {"role": "assistant", "content": "Sorry! Which order was it?"},
    {"role": "user", "content": "VG-1A2B3C4D"},
]


def test_one_chat_makes_one_ticket(agent):
    body = {"text": "Coat is torn", "chat_id": str(uuid4()), "messages": CHAT}
    first, again = (agent.post("/tickets", json=body).json() for _ in range(2))
    assert first == again
    assert [t["id"] for t in agent.get("/tickets").json()] == [first["ticket_id"]]
    other = agent.post("/tickets", json={**body, "chat_id": str(uuid4())}).json()
    assert other["ticket_id"] != first["ticket_id"]


def test_two_taps_at_once_make_one_ticket(agent, monkeypatch):
    # Neither request sees the other's ticket when it starts.
    find = TicketRepository.get_by_chat
    first_looks = iter([None, None])
    monkeypatch.setattr(
        TicketRepository,
        "get_by_chat",
        lambda self, chat_id: next(first_looks, None) or find(self, chat_id),
    )
    body = {"text": "Coat is torn", "chat_id": str(uuid4())}
    responses = [agent.post("/tickets", json=body) for _ in range(2)]
    assert [r.status_code for r in responses] == [200, 200]
    assert len({r.json()["ticket_id"] for r in responses}) == 1
    assert len(agent.get("/tickets").json()) == 1


def test_agents_can_read_the_chat(agent):
    body = {"text": "Coat is torn", "chat_id": str(uuid4()), "messages": CHAT}
    ticket_id = agent.post("/tickets", json=body).json()["ticket_id"]
    assert agent.get(f"/tickets/{ticket_id}").json()["conversation"] == CHAT


def test_escalation_check_sees_the_customers_own_words(client, monkeypatch, llm):
    seen = []
    monkeypatch.setattr(
        graph,
        "escalation_chain",
        RunnableLambda(lambda x: seen.append(x["ticket"]) or llm["escalation"]),
    )
    client.post("/tickets", json={"text": "Coat is torn", "messages": CHAT})
    assert "I'll sue you!" in seen[0] and "Which order" not in seen[0]


def test_card_numbers_reach_neither_the_ai_nor_the_database(agent, prompts):
    text = "Card 4111 1111 1111 1111 failed, tracking 4111111111111112"
    hidden = "Card [card number removed] failed, tracking 4111111111111112"
    ask(agent, text)
    assert prompts[0][1].content == hidden
    message = {"role": "user", "content": text}
    ticket_id = agent.post("/tickets", json={"text": text, "messages": [message]}).json()[
        "ticket_id"
    ]
    ticket = agent.get(f"/tickets/{ticket_id}").json()
    assert ticket["text"] == ticket["conversation"][0]["content"] == hidden
