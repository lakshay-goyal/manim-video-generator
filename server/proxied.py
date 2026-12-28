"""For a server that runs behind web/proxy.ts, as it does on Vercel."""

from __future__ import annotations

import hmac

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

SECRET, VISITOR = b"x-proxy-secret", b"x-visitor"


class OnlyFromProxy:
    """Turns away whoever does not know the secret, as the server has a public address of its own.

    The proxy also says who the visitor is: sign-in attempts are counted per address, and the
    connection only has the address of the proxy.
    """

    def __init__(self, app: ASGIApp, secret: str):
        self._app = app
        self._secret = secret.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            if not hmac.compare_digest(headers.get(SECRET, b""), self._secret):
                await JSONResponse({"detail": "Not allowed."}, 403)(scope, receive, send)
                return
            scope = dict(scope, headers=[h for h in scope["headers"] if h[0] not in (SECRET, VISITOR)])
            if visitor := headers.get(VISITOR):
                scope["client"] = (visitor.decode("latin-1"), 0)
        await self._app(scope, receive, send)
