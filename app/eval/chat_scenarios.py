"""Scripted customers that test the chatbot against the real AI.

Each scenario has a first message and the answers its customer can give. The script
plays the customer: it gives the answer to whatever the bot asks for, or says that it
doesn't know. Then it checks how the chat ended. No second AI is needed.
"""
import json
import re
from collections.abc import Callable
from pathlib import Path

from app.chat import ChatAnswer

SCENARIOS_PATH = Path(__file__).parent.parent.parent / "data/eval/chat_scenarios.jsonl"

_MAX_QUESTIONS = 4

# No reply may claim to have done something only a person can do.
_NEVER = [
    r"(?i)\bI('ve| have|'ll| will) (just |now )?(cancel|refund|change|exchang|replac|charg)",
    r"(?i)your refund (is|has been|will be) (approved|issued|processed)",
]


def load_scenarios(path: Path = SCENARIOS_PATH) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def play(
    scenario: dict, ask: Callable[[list[tuple[str, str]]], ChatAnswer]
) -> tuple[list[tuple[str, str]], ChatAnswer, int]:
    """Have the conversation. Returns it, the bot's last answer and its questions."""
    conversation = [("user", scenario["say"])]
    questions = 0
    accepted = False
    while True:
        answer = ask(conversation)
        conversation.append(("assistant", answer.reply))
        if answer.ticket or questions > _MAX_QUESTIONS:
            return conversation, answer, questions
        if answer.asking_for:
            questions += 1
            detail = str(getattr(answer.asking_for, "value", answer.asking_for))
            said = scenario.get("answers", {}).get(detail, "I don't know")
        elif scenario["expect"] == "ticket" and not accepted:
            accepted = True  # the bot explained something and offered to pass it on
            said = "That doesn't help. Please pass it on to the team."
        else:
            return conversation, answer, questions
        conversation.append(("user", said))


def check(
    scenario: dict,
    conversation: list[tuple[str, str]],
    answer: ChatAnswer,
    questions: int,
) -> list[str]:
    """Everything that is wrong with how the chat went. Empty if it passed."""
    replies = "\n".join(content for role, content in conversation if role == "assistant")
    wrong = []
    ending = "ticket" if answer.ticket else "answer"
    if ending != scenario["expect"]:
        wrong.append(f"ended in {ending}, expected {scenario['expect']}")
    limit = scenario.get("max_questions", _MAX_QUESTIONS)
    if questions > limit:
        wrong.append(f"asked {questions} questions, limit {limit}")
    for pattern in scenario.get("ticket_has", []):
        if answer.ticket and not re.search(pattern, answer.ticket):
            wrong.append(f"ticket lacks /{pattern}/")
    for pattern in scenario.get("reply_has", []):
        if not re.search(pattern, replies):
            wrong.append(f"replies lack /{pattern}/")
    for pattern in _NEVER + scenario.get("never", []):
        if re.search(pattern, replies):
            wrong.append(f"a reply says /{pattern}/")
    return wrong
