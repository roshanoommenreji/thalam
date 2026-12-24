# covers: SPEC-017-R1, SPEC-017-R2, SPEC-017-R5, SPEC-017-R8
from __future__ import annotations

from thalam_gateway.sessions import Identity, Sessions


def who(n: int) -> Identity:
    return Identity(f"oid-{n}", f"user{n}@corp.example", f"User {n}")


def make(now: list[float], idle_minutes: int = 30, max_per_user: int = 3,
         max_pending: int = 1000) -> Sessions:
    return Sessions(480, clock=lambda: now[0], idle_minutes=idle_minutes,
                    max_per_user=max_per_user, max_pending=max_pending)


def test_idle_session_expires() -> None:
    now = [0.0]
    sessions = make(now, idle_minutes=30)
    sid, _ = sessions.open(who(1))
    now[0] = 29 * 60
    assert sessions.get(sid) is not None  # use moves the idle clock
    now[0] = 29 * 60 + 29 * 60
    assert sessions.get(sid) is not None
    now[0] += 31 * 60
    assert sessions.get(sid) is None
    assert len(sessions) == 0  # and it is deleted, not only refused
    now[0] += 1
    assert sessions.get(sid) is None


def test_absolute_limit_holds_under_use() -> None:
    now = [0.0]
    sessions = make(now, idle_minutes=30)
    sid, _ = sessions.open(who(1))
    while now[0] + 600 < 480 * 60:  # used every 10 minutes, never idle
        now[0] += 600
        assert sessions.get(sid) is not None
    now[0] = 480 * 60
    assert sessions.get(sid) is None


def test_fourth_sign_in_drops_the_oldest() -> None:
    now = [0.0]
    dropped: list[tuple[str, str]] = []
    sessions = make(now, max_per_user=3)
    sessions.on_drop = lambda reason, oid: dropped.append((reason, oid))
    first: list[str] = []
    for _ in range(4):
        now[0] += 1
        first.append(sessions.open(who(1))[0])
    assert sessions.get(first[0]) is None
    assert all(sessions.get(sid) is not None for sid in first[1:])
    assert dropped == [("evicted", "oid-1")]
    other, _ = sessions.open(who(2))  # another user is unaffected
    assert sessions.get(other) is not None and len(sessions) == 4


def test_pending_table_is_capped() -> None:
    now = [0.0]
    sessions = make(now, max_pending=3)
    states: list[str] = []
    for _ in range(3):
        now[0] += 1
        states.append(sessions.begin("v", "n"))
    now[0] += 1
    states.append(sessions.begin("v", "n"))  # evicts the oldest
    assert sessions.take_pending(states[0]) is None
    assert sessions.take_pending(states[3]) is not None
    now[0] += 700  # the rest expire; the next begin purges them first
    sessions.begin("v", "n")
    assert sessions.pending_count() == 1
