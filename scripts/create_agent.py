"""Create a support agent who can sign in to the workspace, or reset a password.

Run from the project root:
    python -m scripts.create_agent agent@example.com "Agent Name"
With Docker:
    docker compose exec api python -m scripts.create_agent agent@example.com "Agent Name"
"""
import argparse
import getpass

from app.auth import save_agent
from app.db.session import init_db


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("email")
    parser.add_argument("name")
    args = parser.parse_args()

    password = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != password:
        raise SystemExit("The passwords don't match.")

    init_db()
    try:
        created = save_agent(args.email, args.name, password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(f"{'Created' if created else 'Updated'} {args.email}.")


if __name__ == "__main__":
    main()
