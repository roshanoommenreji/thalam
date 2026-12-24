# covers: SPEC-017-R3, SPEC-017-R4, SPEC-017-R7, SPEC-017-R9
from __future__ import annotations

from pathlib import Path

from gateway_world import MY_OID, ORIGIN, World, make_world

SECRET_WORDS = ("sid=", "csrf", "token", "secret", "Authorization")


def test_removed_user_loses_the_session(world: World) -> None:
    first, _ = world.sign_in()
    second, _ = world.sign_in()
    assert first.get("/api/me").status_code == 200
    object.__setattr__(world.settings, "allowed", frozenset())  # taken off the allow-list
    assert first.get("/api/me").status_code == 403
    assert second.get("/api/me").status_code == 401  # every session of theirs is gone
    assert len(world.sessions) == 0


def test_logout_ends_the_session_for_a_replayed_cookie(world: World) -> None:
    client, csrf = world.sign_in()
    cookie = client.cookies["sid"]
    assert client.post("/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}
                       ).status_code == 204
    client.cookies.set("sid", cookie)  # the attacker replays the old cookie
    assert client.get("/api/me").status_code == 401


def test_sign_in_endpoints_are_rate_limited(tmp_path: Path) -> None:
    world = make_world(tmp_path, auth_per_minute=3)
    codes = [world.client.get("/login").status_code for _ in range(5)]
    assert codes == [302, 302, 302, 429, 429]
    refused = world.client.get("/auth/callback", params={"code": "x", "state": "y"})
    assert refused.status_code == 429 and int(refused.headers["Retry-After"]) > 0


def test_refusals_are_logged_without_secrets(tmp_path: Path) -> None:
    lines: list[str] = []
    world = make_world(tmp_path, auth_per_minute=2, per_day=1, log=lines.append)
    client, csrf = world.sign_in()  # two sign-in requests
    world.client.get("/login")  # the third from this address: refused
    headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    client.post("/api/ask", json={"question": "hi"}, headers=headers)
    client.post("/api/ask", json={"question": "hi"}, headers=headers)  # daily refusal
    object.__setattr__(world.settings, "allowed", frozenset())
    client.get("/api/me")  # removed
    text = "\n".join(lines)
    for reason in ("rate", "daily", "removed"):
        assert f"reason={reason}" in text
    assert MY_OID in text
    assert not any(word.lower() in text.lower() for word in SECRET_WORDS)
