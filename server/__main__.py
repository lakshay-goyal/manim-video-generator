"""Run with: uv run python -m server"""

from __future__ import annotations

import os
import sys

import uvicorn

from tutor.llm import AgentError

from .app import create_app
from .database import make_database
from .storage import make_store


class Server(uvicorn.Server):
    """Uvicorn waits for open connections before it stops, and event streams never end alone."""

    def handle_exit(self, sig, frame) -> None:
        self.config.app.state.service.close_pages()
        super().handle_exit(sig, frame)


def main() -> int:
    try:
        store, database = make_store(), make_database()
        store.check()
        database.check()
    except AgentError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if store.kind != "r2":
        place = "a Docker volume" if store.kind == "docker" else "the folder data/"
        print(f"Cloudflare R2 is not set up, so video files are kept in {place}. See .env.example.")
    config = uvicorn.Config(
        create_app(store, database),
        host=os.environ.get("HOST") or "127.0.0.1",
        port=int(os.environ.get("PORT") or 8420),
        timeout_graceful_shutdown=5,
    )
    Server(config).run()
    database.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
