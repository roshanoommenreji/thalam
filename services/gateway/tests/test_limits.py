# covers: SPEC-005-R5
from __future__ import annotations

from pathlib import Path

from gateway_world import ORIGIN, World, make_world
from thalam_gateway.limits import RateLimit


def test_the_eleventh_question_in_a_minute_is_refused_and_a_minute_later_it_is_not() -> None:
    now = [0.0]
    limit = RateLimit(10, clock=lambda: now[0])
    assert all(limit.allow("a") for _ in range(10))
    assert not limit.allow("a")
    assert limit.allow("b")  # another user is unaffected
    now[0] = 61.0
    assert limit.allow("a")


def ask(world: World, text: str) -> str:
    client, csrf = world.sign_in()
    return client.post("/api/ask", json={"question": text},
                       headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}).text


def test_a_too_long_question_gets_a_plain_error_and_no_turn(tmp_path: Path) -> None:
    world = make_world(tmp_path, max_question=20)
    body = ask(world, "x" * 21)
    assert "event: error" in body and "limited to 20 characters" in body
    assert body.rstrip().endswith("event: done\ndata: {}")
    assert world.turns == []


def test_the_third_question_inside_a_minute_is_refused_when_the_limit_is_two(
        tmp_path: Path) -> None:
    world = make_world(tmp_path, per_minute=2)
    client, csrf = world.sign_in()
    headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    for _ in range(2):
        assert "event: error" not in client.post("/api/ask", json={"question": "hi"},
                                                 headers=headers).text
    third = client.post("/api/ask", json={"question": "hi"}, headers=headers).text
    assert "Too many questions: wait a moment." in third
    assert len(world.turns) == 2


def test_the_default_limits_come_from_settings(world: World) -> None:
    assert world.settings.max_question == 1000 and world.settings.per_minute == 10
