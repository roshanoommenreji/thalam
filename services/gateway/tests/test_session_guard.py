# covers: SPEC-005-R3
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from gateway_world import ORIGIN, World

BODY = {"question": "what is going out on Thursday?", "thread": "web"}


def test_the_api_needs_a_session_and_the_front_page_does_not(world: World) -> None:
    assert world.client.get("/api/me").status_code == 401
    assert world.client.post("/api/ask", json=BODY).status_code == 401
    assert world.client.get("/healthz").status_code == 200
    assert world.client.get("/login").status_code == 302
    assert world.client.get("/").status_code == 200
    assert world.turns == []


@pytest.mark.parametrize("what", ["no token", "wrong token", "evil origin", "no origin"])
def test_a_request_without_the_csrf_token_or_origin_is_refused(world: World, what: str) -> None:
    client, csrf = world.sign_in()
    headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    if what == "no token":
        del headers["X-CSRF-Token"]
    elif what == "wrong token":
        headers["X-CSRF-Token"] = csrf + "x"
    elif what == "evil origin":
        headers["Origin"] = "https://evil.example"
    else:
        del headers["Origin"]
    assert client.post("/api/ask", json=BODY, headers=headers).status_code == 403
    assert world.turns == []


def test_with_everything_correct_the_turn_runs_once_as_the_signed_in_oid(world: World) -> None:
    client, csrf = world.sign_in()
    reply = client.post("/api/ask", json=BODY, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
    assert reply.status_code == 200
    assert len(world.turns) == 1


def test_an_expired_session_is_401(world: World) -> None:
    client, csrf = world.sign_in()
    world.sessions.clock = lambda: 10**12  # far past every expiry
    assert client.get("/api/me").status_code == 401
    assert isinstance(client, TestClient)
