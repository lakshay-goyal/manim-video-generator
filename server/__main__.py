"""Run with: uv run python -m server"""

from __future__ import annotations

import os
import sys

import uvicorn

from tutor.llm import AgentError

from .app import create_app
from .auth import PROVIDERS, Auth, providers
from .database import make_database


class Server(uvicorn.Server):
    """Uvicorn waits for open connections before it stops, and event streams never end alone."""

    def handle_exit(self, sig, frame) -> None:
        self.config.app.state.service.close_pages()
        super().handle_exit(sig, frame)


def main() -> int:
    port = int(os.environ.get("PORT") or 8420)
    try:
        database = make_database()
        database.check()
        auth = Auth(database, port)
        auth.start()
    except AgentError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for name in PROVIDERS:
        if name not in providers():
            key = name.upper()
            print(f"Sign-in with {name} is off. It needs {key}_CLIENT_ID and {key}_CLIENT_SECRET.")
    config = uvicorn.Config(
        create_app(database, auth),
        host=os.environ.get("HOST") or "127.0.0.1",
        port=port,
        timeout_graceful_shutdown=5,
    )
    Server(config).run()
    database.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
