# covers: SPEC-017-R6
from __future__ import annotations

from pathlib import Path

from gateway_world import ORIGIN, make_world
from thalam_gateway.limits import RateLimit


def test_daily_budget(tmp_path: Path) -> None:
    world = make_world(tmp_path, per_day=3, per_minute=100)
    client, csrf = world.sign_in()
    headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    for _ in range(3):
        assert client.post("/api/ask", json={"question": "hi"}, headers=headers).status_code == 200
    over = client.post("/api/ask", json={"question": "hi"}, headers=headers)
    assert over.status_code == 429 and int(over.headers["Retry-After"]) > 0
    assert "daily" in over.text.lower()
    assert len(world.turns) == 3


def test_the_window_rolls_and_users_are_separate() -> None:
    now = [0.0]
    limit = RateLimit(2, window=86400, clock=lambda: now[0])
    assert limit.allow("a") and limit.allow("a") and not limit.allow("a")
    assert limit.retry_after("a") == 86400
    assert limit.allow("b")
    now[0] = 86401.0
    assert limit.allow("a")
