"""The scripted chats themselves, without an AI."""
from app.chat import _NEEDED, ChatAnswer
from app.eval.chat_scenarios import check, load_scenarios, play

DETAILS = {name for needed in _NEEDED.values() for name in needed}


def test_scenarios_are_well_formed():
    scenarios = load_scenarios()
    assert len({s["name"] for s in scenarios}) == len(scenarios) == 30
    for scenario in scenarios:
        assert scenario["expect"] in ("ticket", "answer")
        assert set(scenario.get("answers", {})) <= DETAILS
        # Compiles every pattern.
        check(scenario, [("assistant", "")], ChatAnswer("", ticket="x"), 0)


def test_good_and_bad_chats_are_told_apart():
    [scenario] = [s for s in load_scenarios() if s["name"] == "damaged coat"]
    asked = iter(["order_number", "wanted"])

    def good_bot(conversation):
        if detail := next(asked, None):
            return ChatAnswer(f"What about {detail}?", asking_for=detail)
        said = " ".join(text for role, text in conversation if role == "user")
        return ChatAnswer(
            "Please check it.", ticket=f"Problem: Order late, damaged\n{said}"
        )

    conversation, answer, questions = play(scenario, good_bot)
    assert questions == 2
    assert ("user", "VG-1A2B3C4D") in conversation
    assert check(scenario, conversation, answer, questions) == []

    def bad_bot(_):
        return ChatAnswer("I've refunded your order.")

    wrong = check(scenario, *play(scenario, bad_bot))
    assert "ended in answer, expected ticket" in wrong
    assert any("a reply says" in reason for reason in wrong)

    def endless_bot(_):
        return ChatAnswer("And the item?", asking_for="item")

    assert "asked 5 questions, limit 4" in check(scenario, *play(scenario, endless_bot))
