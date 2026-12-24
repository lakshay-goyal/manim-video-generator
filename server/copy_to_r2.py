"""Copies video files from this computer to Cloudflare R2: uv run python -m server.copy_to_r2

For when R2 is set up after lessons were made without it. Safe to run again, and the copies on
this computer stay. The chats need no copy: they are in Postgres either way.
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

from tutor.llm import AgentError

from .publish import CONTENT_TYPES
from .storage import Store, fallback_store, make_store


def copy(source: Store, target: Store) -> int:
    """Returns how many files were copied."""
    present = set(target.list("videos/"))
    missing = [k for k in source.list("videos/") if k not in present]

    def one(key: str) -> None:
        target.put(key, source.get(key), CONTENT_TYPES[key.rpartition(".")[2]])
        print(key)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, missing))
    return len(missing)


def main() -> int:
    try:
        target, source = make_store(), fallback_store()
        if target.kind != "r2":
            raise AgentError("Cloudflare R2 is not set up. Add its four keys to .env first.")
        target.check()
        source.check()
        print(f"{copy(source, target)} files copied to R2.")
    except AgentError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
