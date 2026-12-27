"""Gives the chats that belong to nobody to an account:
uv run python -m server.claim you@example.com

Those are the chats from before there were accounts, and imported videos. Stop the server first: it
holds the chats in memory and would write them back without an owner.
"""

from __future__ import annotations

import sys

from tutor.llm import AgentError

from .database import make_database


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python -m server.claim <email of the account>", file=sys.stderr)
        return 2
    email = sys.argv[1]
    try:
        database = make_database()
        database.check()
        count = database.claim(email)
        database.close()
    except AgentError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if count is None:
        print(f"There is no account for {email}. Sign up in the app first.", file=sys.stderr)
        return 1
    print(f"{count} chat{'' if count == 1 else 's'} given to {email}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
