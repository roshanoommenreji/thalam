"""Fixtures for the approver's tests: the real roles and tables, and a Slack that goes nowhere."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from thalam_approver.fakes import FakeSlack
from thalam_approver.loop import Loop
from thalam_shared.approval import Timings

Switch = Callable[[str | None], Session]
CHANNEL = "C0TEST"
TIMINGS = Timings(15, 30, 240)


@dataclass
class World:
    db: Session
    as_role: Switch
    slack: FakeSlack

    def file(self, version: str = "3.3.0", *, age: int = 0, filed_by: str = "bob",
             cls: str = "ask", status: str = "pending") -> int:
        """File a proposal as the owner, `age` minutes ago on the database's clock."""
        self.as_role(None)
        new_id: int = self.db.execute(text(
            "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
            " policy_class, reason, status, at) VALUES ('release_records', 'payments-gw', :v,"
            " 'release_records:payments-gw@' || CAST(:v AS text), :by, 't1', :cls, '', :status,"
            " now() - make_interval(mins => :age)) RETURNING id"),
            {"v": version, "by": filed_by, "cls": cls, "status": status, "age": age}).scalar_one()
        return new_id

    def age_to(self, number: int, minutes: int) -> None:
        """Make a proposal `minutes` old by moving its filing time (a test-only owner write)."""
        self.as_role(None)
        self.db.execute(text("UPDATE proposal SET at = now() - make_interval(mins => :m)"
                             " WHERE id = :p"), {"m": minutes, "p": number})

    def decide(self, number: int, verdict: str = "approve", who: str = "alice") -> None:
        self.as_role(None)
        self.db.execute(text("INSERT INTO decision (proposal_id, verdict, decided_by, reason)"
                             " VALUES (:p, :v, :w, '')"), {"p": number, "v": verdict, "w": who})

    def outcome(self, number: int, result: str = "done") -> None:
        self.as_role(None)
        self.db.execute(text("INSERT INTO outcome (proposal_id, result) VALUES (:p, :r)"),
                        {"p": number, "r": result})

    def notices(self, number: int) -> list[str]:
        self.as_role(None)
        rows = self.db.execute(text("SELECT kind FROM approval_notice WHERE proposal_id = :p"
                                    " ORDER BY id"), {"p": number})
        return [kind for (kind,) in rows]

    @contextmanager
    def begin(self) -> Iterator[Connection]:
        """A connection as the approver's role, the way the real program opens one."""
        yield self.as_role("thalam_approver").connection()

    def loop(self, timings: Timings = TIMINGS) -> Loop:
        return Loop(self.begin, self.slack, CHANNEL, timings, timings.expire)


@pytest.fixture
def world(db: Session, as_role: Switch) -> World:
    return World(db, as_role, FakeSlack())
