"""The resumer wakes a paused chat when its proposal has an outcome (SPEC-008-R9)."""
# covers: SPEC-008-R9

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from langgraph.types import Command
from sqlalchemy import text
from sqlalchemy.orm import Session
from thalam_gateway import resumer
from thalam_gateway.resumer import Outcome

Switch = Callable[[str | None], Session]
OID = "11111111-aaaa-bbbb-cccc-ddddeeeeffff"


@dataclass
class State:
    next: tuple[str, ...]
    values: dict[str, Any]


@dataclass
class FakeApp:
    paused: dict[str, int] = field(default_factory=dict)  # thread id -> proposal number
    resumed: list[tuple[str, Any]] = field(default_factory=list)
    explode_on: str = ""

    def get_state(self, config: dict[str, Any]) -> State:
        tid = config["configurable"]["thread_id"]
        if tid in self.paused:
            return State(("wait",), {"facts": {"proposal": self.paused[tid]}})
        return State((), {})

    def invoke(self, command: Command[Any], config: dict[str, Any]) -> None:
        tid = config["configurable"]["thread_id"]
        if tid == self.explode_on:
            raise RuntimeError("boom")
        self.resumed.append((tid, command.resume))
        self.paused.pop(tid, None)


def once(app: FakeApp, outcomes: list[Outcome], log: list[str] | None = None) -> list[str]:
    return resumer.resume_once(app, threading.Lock(), lambda: outcomes,
                               (log if log is not None else []).append)


def test_a_paused_thread_is_resumed_once_with_the_outcome_word() -> None:
    app = FakeApp({f"{OID}:web": 409})
    assert once(app, [(409, OID, "web", "done")]) == ["proposal 409: resumed"]
    assert app.resumed == [(f"{OID}:web", "done")]


def test_a_second_pass_resumes_nothing() -> None:
    app = FakeApp({f"{OID}:web": 409})
    outcomes = [(409, OID, "web", "done")]
    once(app, outcomes)
    assert once(app, outcomes) == [] and len(app.resumed) == 1


def test_a_thread_that_is_not_paused_is_left_alone() -> None:
    app = FakeApp()
    assert once(app, [(409, OID, "web", "done")]) == [] and app.resumed == []


def test_a_thread_paused_for_another_proposal_is_left_alone() -> None:
    app = FakeApp({f"{OID}:web": 500})
    assert once(app, [(409, OID, "web", "done")]) == [] and app.resumed == []


def test_an_unknown_outcome_word_is_skipped_and_logged() -> None:
    app, log = FakeApp({f"{OID}:web": 409}), list[str]()
    once(app, [(409, OID, "web", "exploded")], log)
    assert app.resumed == [] and log and "exploded" not in " ".join(log)


@pytest.mark.parametrize("filed_by, thread", [("a:b", "web"), (OID, "bad thread!"), (OID, ".hid")])
def test_an_identity_or_thread_that_cannot_make_a_thread_id_is_skipped(
        filed_by: str, thread: str) -> None:
    app = FakeApp()
    assert once(app, [(1, filed_by, thread, "done")]) == [] and app.resumed == []


def test_an_error_on_one_thread_does_not_stop_the_others() -> None:
    app = FakeApp({f"{OID}:a": 1, f"{OID}:b": 2}, explode_on=f"{OID}:a")
    log: list[str] = []
    done = once(app, [(1, OID, "a", "done"), (2, OID, "b", "denied")], log)
    assert done == ["proposal 2: resumed"] and app.resumed == [(f"{OID}:b", "denied")]
    assert any("proposal 1" in line and "RuntimeError" in line for line in log)


def test_the_lock_is_held_while_a_thread_is_resumed() -> None:
    lock, seen = threading.Lock(), []

    class Watching(FakeApp):
        def invoke(self, command: Command[Any], config: dict[str, Any]) -> None:
            seen.append(lock.locked())
            super().invoke(command, config)

    app = Watching({f"{OID}:web": 1})
    resumer.resume_once(app, lock, lambda: [(1, OID, "web", "done")], lambda line: None)
    assert seen == [True]


def test_the_background_loop_resumes_and_stops_cleanly() -> None:
    app = FakeApp({f"{OID}:web": 1})
    done = threading.Event()

    def outcomes() -> list[Outcome]:
        done.set()
        return [(1, OID, "web", "done")]

    stopper = resumer.start(app, threading.Lock(), outcomes, every=0.05, log=lambda line: None)
    assert done.wait(2)
    stopper.stop()
    assert app.resumed == [(f"{OID}:web", "done")] and not stopper.alive()


def _file(db: Session, as_role: Switch, who: str, thread: str, version: str,
          result: str | None, age: str = "0 minutes") -> int:
    as_role(None)
    number: int = db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status) VALUES ('release_records', 'payments-gw', :v,"
        " 'release_records:payments-gw@' || :v, :who, :t, 'ask', '', 'pending') RETURNING id"),
        {"v": version, "who": who, "t": thread}).scalar_one()
    if result is not None:
        db.execute(text("INSERT INTO outcome (proposal_id, result, at) VALUES (:p, :r,"
                        " now() - CAST(:age AS interval))"),
                   {"p": number, "r": result, "age": age})
    return number


def test_recent_outcomes_as_the_agent_role_newest_first_and_only_six_hours(
        db: Session, as_role: Switch) -> None:
    old = _file(db, as_role, OID, "web", "1.0.0", "done", "7 hours")
    first = _file(db, as_role, OID, "web", "1.0.1", "denied", "2 hours")
    second = _file(db, as_role, "alice", "t9", "1.0.2", "done")
    _file(db, as_role, OID, "web", "1.0.3", None)  # no outcome yet
    as_role("thalam_agent")
    rows = resumer.recent_outcomes(db.connection())
    assert [r[0] for r in rows] == [second, first] and old not in [r[0] for r in rows]
    assert rows[0] == (second, "alice", "t9", "done")
