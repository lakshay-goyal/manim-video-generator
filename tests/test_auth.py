"""Accounts, with the real better-auth. Only the servers of Google and GitHub are stand-ins."""

import shutil
import socket
import threading
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import uvicorn
from test_server import until

from server import auth as server_auth
from server.__main__ import Server
from server.app import create_app
from server.auth import Auth
from tutor.llm import AgentError

pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (server_auth.WEB / "node_modules" / "better-auth").is_dir(),
    reason="needs Node.js and: npm --prefix web install",
)

PASSWORD = "correct horse"

# Loaded into Node before better-auth. The code in the callback is "name email" of the person.
PROVIDERS = """
const real = globalThis.fetch;
const json = (body) => new Response(JSON.stringify(body),
  { headers: { 'content-type': 'application/json' } });
const part = (body) => Buffer.from(JSON.stringify(body)).toString('base64url');
globalThis.fetch = async (input, init) => {
  const request = new Request(input, init);
  const { hostname, pathname } = new URL(request.url);
  const token = (request.headers.get('authorization') ?? '').replace(/^\\w+ /, '');
  if (pathname.endsWith('/token') || pathname.endsWith('/access_token')) {
    const form = new URLSearchParams(await request.text());
    const [name, email] = form.get('code').split(' ');
    const claims = { sub: name, name, email, email_verified: true, aud: 'google-id',
      iss: 'https://accounts.google.com', exp: 4e9, iat: 1 };
    return json({ access_token: Buffer.from(form.get('code')).toString('hex'),
      token_type: 'bearer', scope: 'x',
      ...(hostname.includes('google') && { id_token: `${part({ alg: 'none' })}.${part(claims)}.x` }) });
  }
  if (hostname === 'api.github.com') {
    const [name, email] = Buffer.from(token, 'hex').toString().split(' ');
    return pathname === '/user' ? json({ id: name, login: name, name, email, avatar_url: '' })
      : json([{ email, primary: true, verified: true, visibility: 'public' }]);
  }
  return real(input, init);
};
"""


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def settings(monkeypatch, tmp_path):
    for name in ("BETTER_AUTH_URL", "ALLOWED_HOSTS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BETTER_AUTH_SECRET", "mB7xQ2vK9pLr4TzN8wYc3HdF6jGs1AeU")
    for name in ("GOOGLE", "GITHUB"):
        monkeypatch.setenv(f"{name}_CLIENT_ID", f"{name.lower()}-id")
        monkeypatch.setenv(f"{name}_CLIENT_SECRET", f"{name.lower()}-secret")
    (tmp_path / "providers.mjs").write_text(PROVIDERS)
    monkeypatch.setenv("NODE_OPTIONS", f"--import={tmp_path / 'providers.mjs'}")
    monkeypatch.setattr(server_auth, "PASSED_ON", (*server_auth.PASSED_ON, "NODE_OPTIONS"))
    return monkeypatch


class Site:
    def __init__(self, database):
        self.port = free_port()
        self.auth = Auth(database, self.port)
        self.auth.start()
        app = create_app(database, self.auth)
        self.server = Server(uvicorn.Config(app, port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        until(lambda: self.server.started)
        self.visitors = []

    def visitor(self, host="127.0.0.1"):
        """A browser with nothing in it."""
        url = f"http://{host}:{self.port}"
        self.visitors.append(httpx.Client(base_url=url, timeout=10, headers={"origin": url}))
        return self.visitors[-1]

    def stop(self):
        for visitor in self.visitors:
            visitor.close()
        self.server.handle_exit(2, None)
        self.thread.join(10)
        assert not self.thread.is_alive()
        assert self.auth._process.poll() == 0


@pytest.fixture
def site(settings, database):
    site = Site(database)
    yield site
    site.stop()


def sign_up(visitor, email="Ada@example.com", password=PASSWORD):
    return visitor.post(
        "/api/auth/sign-up/email", json={"name": "Ada", "email": email, "password": password})


def sign_in(visitor, email="ada@example.com", password=PASSWORD, **more):
    return visitor.post(
        "/api/auth/sign-in/email", json={"email": email, "password": password}, **more)


def who(visitor):
    session = visitor.get("/api/auth/get-session").json()
    return session and session["user"]["email"]


def with_provider(visitor, provider, person):
    """Sign in with Google or GitHub as "name email". Returns where the browser ends up."""
    r = visitor.post("/api/auth/sign-in/social", json={
        "provider": provider, "callbackURL": "/c/1", "errorCallbackURL": "/login?next=%2Fc%2F1"})
    assert r.status_code == 200, r.text
    there = urlparse(r.json()["url"])
    asked = {k: v[0] for k, v in parse_qs(there.query).items()}
    assert there.hostname == {"google": "accounts.google.com", "github": "github.com"}[provider]
    assert asked["client_id"] == f"{provider}-id"
    assert asked["redirect_uri"] == str(visitor.base_url.join(f"/api/auth/callback/{provider}"))
    r = visitor.get(asked["redirect_uri"], params={"code": person, "state": asked["state"]})
    assert r.status_code == 302, r.text
    return r.headers["location"]


def test_sign_up_out_and_in(site):
    ada, stranger = site.visitor(), site.visitor()
    assert who(ada) is None and ada.get("/api/chats").status_code == 401
    r = sign_up(ada)
    assert r.status_code == 200, r.text
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" not in cookie
    assert who(ada) == "ada@example.com" and ada.get("/api/chats").json() == {"chats": []}
    # Her cookie is not kept anywhere on the way.
    assert who(stranger) is None and stranger.get("/api/chats").status_code == 401

    kept = {"cookie": "; ".join(f"{k}={v}" for k, v in ada.cookies.items())}
    assert ada.post("/api/auth/sign-out", json={}).status_code == 200
    assert who(ada) is None and ada.get("/api/chats").status_code == 401
    assert stranger.get("/api/chats", headers=kept).status_code == 401  # the session itself ended

    ada = site.visitor()
    wrong = sign_in(ada, password="wrong horse")
    assert wrong.status_code == 401 and wrong.json()["message"] == "Invalid email or password"
    assert sign_in(ada).status_code == 200 and ada.get("/api/chats").status_code == 200


def test_bad_accounts_are_refused(site):
    ada = site.visitor()
    assert sign_up(ada, password="short").status_code == 400
    assert sign_up(ada).status_code == 200
    again = sign_up(site.visitor(), email="ada@EXAMPLE.com")
    assert again.status_code == 422 and "already exists" in again.json()["message"]


def test_forged_cookie(site):
    ada = site.visitor()
    sign_up(ada)
    [(name, value)] = ada.cookies.items()
    token, _, signature = value.partition(".")
    for bad in (token, f"{token}.{'A' * len(signature)}", "x"):
        r = site.visitor().get("/api/chats", headers={"cookie": f"{name}={bad}"})
        assert r.status_code == 401


@pytest.mark.parametrize("provider", ["google", "github"])
def test_sign_in_with_a_provider(site, provider):
    grace = site.visitor("localhost")
    assert with_provider(grace, provider, "grace grace@example.com") == "/c/1"
    assert who(grace) == "grace@example.com" and grace.get("/api/chats").status_code == 200
    again = site.visitor()
    with_provider(again, provider, "grace grace@example.com")
    ids = [v.get("/api/auth/get-session").json()["user"]["id"] for v in (grace, again)]
    assert ids[0] == ids[1]


def test_provider_does_not_open_an_account_that_someone_else_may_have_made(site):
    sign_up(site.visitor(), email="grace@example.com")  # nobody checked that it is her address
    grace = site.visitor()
    there = urlparse(with_provider(grace, "google", "grace grace@example.com"))
    assert there.path == "/login"
    assert parse_qs(there.query) == {"next": ["/c/1"], "error": ["account_not_linked"]}
    assert who(grace) is None


def test_callback_that_was_not_asked_for(site):
    r = site.visitor().get("/api/auth/callback/google", params={"code": "a a@b.c", "state": "x"})
    assert r.status_code == 302 and r.headers["location"].startswith("/login?error=")


def test_other_sites_cannot_use_it(site):
    ada = site.visitor()
    sign_up(ada)
    for path in ("sign-out", "sign-in/email"):
        r = ada.post(f"/api/auth/{path}", json={"email": "ada@example.com", "password": PASSWORD},
                     headers={"origin": "https://evil.example"})
        assert r.status_code == 403
    r = ada.post("/api/auth/sign-in/social",
                 json={"provider": "google", "callbackURL": "https://evil.example"})
    assert r.status_code == 403
    assert who(ada) == "ada@example.com"


def test_guessing_is_slowed_down(settings, database):
    settings.setenv("FORWARDED_ALLOW_IPS", "10.9.9.9")  # by default, a proxy on this computer
    site = Site(database)
    visitor = site.visitor()
    # The address that a visitor claims to have does not count.
    codes = [sign_in(visitor, headers={"x-forwarded-for": f"10.0.0.{n}"}).status_code
             for n in range(6)]
    assert codes[0] == 401 and 429 in codes
    site.stop()


def test_only_better_auth_is_reachable(site):
    ada = site.visitor()
    sign_up(ada)
    for path in ("/api/auth/%2e%2e/%2e%2e/session", "/api/auth/..%2f..%2fsession",
                 "/api/auth/%252e%252e/%252e%252e/session"):
        r = ada.get(path)
        assert r.status_code == 404 and "user_id" not in r.text
    assert ada.post("/api/auth/sign-out", content=b"x" * 70_000).status_code == 413


def test_sign_in_that_broke_down(site):
    ada = site.visitor()
    sign_up(ada)
    site.auth._process.stdin.close()
    site.auth._process.wait(5)
    for path in ("/api/chats", "/api/auth/get-session"):
        r = ada.get(path)
        assert r.status_code == 503 and "not available" in r.json()["detail"]
    assert ada.get("/api/config").status_code == 200


def test_accounts_outlive_a_restart(settings, database):
    site = Site(database)
    ada = site.visitor()
    sign_up(ada)
    kept = ada.cookies
    site.stop()
    site = Site(database)
    ada = site.visitor()
    ada.cookies = kept
    assert ada.get("/api/chats").status_code == 200
    site.stop()


def test_public_address(settings, database):
    settings.setenv("BETTER_AUTH_URL", "https://tutor.example.com")
    settings.setenv("ALLOWED_HOSTS", "tutor.example.com")
    settings.delenv("GITHUB_CLIENT_SECRET")
    site = Site(database)
    ada = site.visitor()
    ada.headers.update({"host": "tutor.example.com", "origin": "https://tutor.example.com"})
    assert ada.get("/api/config").json()["providers"] == ["google"]
    r = sign_up(ada)
    assert r.status_code == 200 and "; Secure" in r.headers["set-cookie"]
    r = ada.post("/api/auth/sign-in/social", json={"provider": "google"})
    [there] = parse_qs(urlparse(r.json()["url"]).query)["redirect_uri"]
    assert there == "https://tutor.example.com/api/auth/callback/google"
    assert ada.post("/api/auth/sign-in/social", json={"provider": "github"}).status_code == 404
    site.stop()


def test_missing_secret_is_explained(settings, database):
    settings.setenv("BETTER_AUTH_SECRET", "short")
    with pytest.raises(AgentError, match="openssl rand"):
        Auth(database, 8420).start()
