"""Test the chatbot with scripted customers and the real AI.

Run from the project root, after any change to the bot's instructions or model:
    python -m scripts.run_chat_eval
    python -m scripts.run_chat_eval --only "damaged coat" --verbose

To compare models, set GROQ_CHAT_MODEL. A full run is about 70 AI requests, which is
most of a day on Groq's free plan, and takes about 8 minutes at its 10 a minute.
"""
import argparse
import time

from groq import APIError, RateLimitError

from app.chat import answer
from app.config import GROQ_CHAT_MODEL
from app.eval.chat_scenarios import check, load_scenarios, play


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="run the scenarios whose name contains this")
    parser.add_argument("--pause", type=float, default=6.5, help="seconds between requests")
    parser.add_argument("--verbose", action="store_true", help="print every chat")
    args = parser.parse_args()

    def ask(conversation):
        time.sleep(args.pause)
        return answer(conversation)

    scenarios = [s for s in load_scenarios() if (args.only or "") in s["name"]]
    print(f"{len(scenarios)} chats with {GROQ_CHAT_MODEL}\n")
    failed = 0
    for scenario in scenarios:
        try:
            conversation, last, asked = play(scenario, ask)
        except RateLimitError as exc:
            raise SystemExit(f"Stopped before {scenario['name']!r}: {exc}") from exc
        except APIError as exc:
            failed += 1
            print(f"FAIL {scenario['name']}\n       the AI failed: {exc}")
            continue
        wrong = check(scenario, conversation, last, asked)
        failed += bool(wrong)
        print(f"{'FAIL' if wrong else 'ok  '} {scenario['name']}")
        for reason in wrong:
            print(f"       {reason}")
        if wrong or args.verbose:
            for role, content in conversation:
                print(f"       {role}: {content}")
            if last.ticket:
                print("       ticket: " + last.ticket.replace("\n", " | "))
    print(f"\n{len(scenarios) - failed} of {len(scenarios)} passed")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
