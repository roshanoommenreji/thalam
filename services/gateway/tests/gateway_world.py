from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from thalam_gateway.app import Emit, create_app
from thalam_gateway.fakes import CLIENT, TENANT, FakeIssuer
from thalam_gateway.oidc import Oidc
from thalam_gateway.sessions import Sessions
from thalam_gateway.settings import Settings

ORIGIN = "http://localhost:8000"
ME = "me@corp.example"
MY_OID = "11111111-aaaa-bbbb-cccc-ddddeeeeffff"
OTHER = "other@corp.example"


@dataclass
class World:
    settings: Settings
    issuer: FakeIssuer
    sessions: Sessions
    oidc: Oidc
    client: TestClient
    turns: list[tuple[str, str, str]] = field(default_factory=list)
    script: Any = None  # replace to change what a turn emits

    def callback(self, client: TestClient, *, oid: str = MY_OID, email: str = ME,
                 **token: Any) -> Any:
        """Steps 1 and 2 of sign-in: /login, then a callback with a token the fake issuer minted."""
        first = client.get("/login")
        query = parse_qs(urlparse(first.headers["location"]).query)
        state, nonce = query["state"][0], token.pop("nonce", query["nonce"][0])
        code = f"code-{len(self.issuer.codes)}-{state[:6]}"
        self.issuer.codes[code] = {"id_token": self.issuer.mint(oid=oid, email=email, nonce=nonce,
                                                                **token)}
        return client.get("/auth/callback", params={"code": code, "state": state})

    def sign_in(self, *, oid: str = MY_OID, email: str = ME) -> tuple[TestClient, str]:
        """A signed-in client and its CSRF token."""
        client = TestClient(self.client.app, follow_redirects=False, base_url=ORIGIN)
        assert self.callback(client, oid=oid, email=email).status_code == 302
        return client, client.get("/api/me").json()["csrf"]


def make_world(tmp_path: Path, *, allowed: frozenset[str] | None = None, max_question: int = 1000,
               per_minute: int = 10, real_run: Any = None, read_notice: Any = None,
               per_day: int = 200, auth_per_minute: int = 1000,
               log: Callable[[str], None] = lambda text: None) -> World:
    settings = Settings(TENANT, CLIENT, "secret-for-tests", ORIGIN,
                        frozenset({ME}) if allowed is None else allowed, 480, max_question,
                        per_minute, per_day=per_day, auth_per_minute=auth_per_minute)
    issuer = FakeIssuer()
    sessions = Sessions(settings.session_minutes, max_pending=settings.max_pending)
    oidc = Oidc(settings, httpx.Client(transport=issuer.transport()), sessions,
                authority="https://login.example.test")
    holder: dict[str, World] = {}

    def run_turn(user: str, question: str, thread: str, emit: Emit) -> None:
        world = holder["w"]
        world.turns.append((user, question, thread))
        if world.script is not None:
            world.script(user, question, thread, emit)
        else:
            emit("screen", {"blocked": False, "notice": "", "layers": []})

    (tmp_path / "web").mkdir(exist_ok=True)
    (tmp_path / "web" / "index.html").write_text(
        '<html><body><div id="root"></div><script src="/assets/x.js"></script></body></html>')
    app = create_app(settings, oidc, sessions, real_run or run_turn, tmp_path / "web",
                     log=log, read_notice=read_notice)
    world = World(settings, issuer, sessions, oidc,
                  TestClient(app, follow_redirects=False, base_url=ORIGIN))
    holder["w"] = world
    return world


@pytest.fixture
def world(tmp_path: Path) -> World:
    return make_world(tmp_path)
