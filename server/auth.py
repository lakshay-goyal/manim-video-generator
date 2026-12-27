"""Who is signed in. Accounts and sessions are kept by better-auth, a library for Node, so it runs
as a program of its own (web/auth/server.ts) that only this server talks to."""

from __future__ import annotations

import asyncio
import os
import subprocess
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import Response

from tutor.config import ROOT
from tutor.llm import AgentError

from .database import Database

WEB = ROOT / "web"
PROVIDERS = ("google", "github")
MAX_BODY = 64 * 1024
# What the program gets to see of the environment, beside the address of the database.
PASSED_ON = (
    "PATH", "HOME", "NODE_EXTRA_CA_CERTS", "BETTER_AUTH_SECRET", "BETTER_AUTH_URL",
    *(f"{p.upper()}_CLIENT_{part}" for p in PROVIDERS for part in ("ID", "SECRET")),
)
# Headers about one connection, and ones that only a proxy may set.
NOT_FORWARDED = {
    "connection", "keep-alive", "transfer-encoding", "upgrade", "te", "trailer", "content-length",
    "accept-encoding", "forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto",
}
NOT_RETURNED = {
    "connection", "keep-alive", "transfer-encoding", "content-length", "content-encoding", "date",
}


class AuthError(Exception):
    """It cannot be told who is signed in."""


def _setting(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def providers() -> list[str]:
    """The services that can be used to sign in, beside an email address and a password."""
    return [
        p for p in PROVIDERS
        if _setting(f"{p.upper()}_CLIENT_ID") and _setting(f"{p.upper()}_CLIENT_SECRET")
    ]


class Auth:
    def __init__(self, database: Database, port: int):
        self._database = database
        self._app_port = port  # of the web app
        self._process: subprocess.Popen | None = None
        self._http: httpx.AsyncClient | None = None

    def start(self) -> None:
        """Blocks until sign-in works. The database must have been checked."""
        if len(_setting("BETTER_AUTH_SECRET")) < 32:
            raise AgentError(
                "BETTER_AUTH_SECRET, which protects sign-ins, is missing or shorter than 32 "
                "characters. Create one with: openssl rand -base64 32\nThen put it in .env."
            )
        if not (WEB / "node_modules" / "better-auth").is_dir():
            raise AgentError("Sign-in is not installed. Run: npm --prefix web install")
        env = {k: v for k in PASSED_ON if (v := _setting(k))}
        env |= self._database.environment()
        env |= {"NODE_ENV": "production", "APP_PORT": str(self._app_port)}
        try:
            self._process = subprocess.Popen(
                ["node", str(WEB / "auth" / "server.ts")], cwd=WEB, env=env, text=True,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                start_new_session=True,  # Ctrl+C is for this server, which then ends the program
            )
        except FileNotFoundError:
            raise AgentError("Node.js, which runs sign-in, is not installed.") from None
        port = self._process.stdout.readline().strip()
        if not port:  # it ended, and has said why
            self._stop()
            raise AgentError("Sign-in could not be started. It needs Node.js 22.18 or newer.")
        self._http = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}", timeout=30, trust_env=False,
            # Never keep a cookie: it would be sent along with the requests of other visitors.
            cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])),
        )

    async def close(self) -> None:
        if self._http:
            await self._http.aclose()
        await asyncio.to_thread(self._stop)

    def _stop(self) -> None:
        if not self._process:
            return
        self._process.stdin.close()  # it ends by itself when this closes
        try:
            self._process.wait(5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        self._process.stdout.close()

    async def user(self, request: Request) -> str | None:
        """The id of the user who sent the request."""
        cookie = request.headers.get("cookie")
        if not cookie:
            return None
        try:
            answer = await self._http.get("/session", headers={"cookie": cookie})
            answer.raise_for_status()
        except httpx.HTTPError as e:
            raise AuthError("Sign-in is not available right now. Try again in a moment.") from e
        return answer.json()["user_id"]

    async def forward(self, request: Request) -> Response:
        """Have better-auth answer a request to /api/auth."""
        if ".." in request.scope["path"]:
            raise HTTPException(404, "This does not exist.")  # it could lead out of /api/auth
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY:
                raise HTTPException(413, "This request is too large.")
        headers = [(k, v) for k, v in request.headers.items() if k not in NOT_FORWARDED]
        if request.client:  # sign-in attempts are limited per address
            headers.append(("x-forwarded-for", request.client.host))
        url = httpx.URL(path=request.scope["path"], query=request.scope["query_string"])
        try:
            answer = await self._http.request(request.method, url, headers=headers, content=body)
        except httpx.HTTPError as e:
            raise AuthError("Sign-in is not available right now. Try again in a moment.") from e
        response = Response(answer.content, answer.status_code)
        for name, value in answer.headers.multi_items():  # there can be several cookies
            if name.lower() not in NOT_RETURNED:
                response.headers.append(name, value)
        return response
