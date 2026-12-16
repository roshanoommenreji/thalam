"""Fixtures for the executor's tests: proposals in the real tables, a graph, fake writers.

Loaded as a pytest plugin from services/conftest.py, like the gateway's gateway_world."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import date

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from thalam_executor.steps import Result, StepFailed
from thalam_shared.graph import Component, Graph, Release, Window, make_graph
from thalam_shared.policy import Verdict
from thalam_shared.proposals import STEP_JIRA, STEP_SNOW, ReleaseRecords

Switch = Callable[[str | None], Session]
ASK = Verdict(klass="ask", reason="")
FREEZE = Window("year-end freeze", "freeze", date(2026, 12, 19), date(2027, 1, 4))


def graph_with(state: str = "ready", window: tuple[date, date] = (date(2026, 12, 15),
                                                                  date(2026, 12, 15))) -> Graph:
    return make_graph([Component("payments-gw", "team-a")], [],
                      [Release("payments-gw", "3.3.0", state, window)], [FREEZE])


class Calls:
    """A writer that remembers what it was asked and what it already made."""

    def __init__(self, step: str, fail: str | None = None) -> None:
        self.step, self.asked, self.fail = step, 0, fail
        self.made: set[str] = set()

    def ensure(self, record: ReleaseRecords) -> tuple[Result, str]:
        self.asked += 1
        if self.fail:
            raise StepFailed(self.fail)
        if record.idempotency_key in self.made:
            return "already_done", "exists"
        self.made.add(record.idempotency_key)
        return "done", "made"


class NoCalls:
    """A writer that fails the test if it is ever used: proof that nothing went out."""

    def ensure(self, record: ReleaseRecords) -> tuple[Result, str]:
        raise AssertionError("the executor called an outside system")


@pytest.fixture
def writers() -> dict[str, Calls]:
    return {STEP_JIRA: Calls(STEP_JIRA), STEP_SNOW: Calls(STEP_SNOW)}


@pytest.fixture
def silent() -> dict[str, NoCalls]:
    return {STEP_JIRA: NoCalls(), STEP_SNOW: NoCalls()}


class Shop:
    """Proposals, decisions and a clock for one test, all inside the test's transaction."""

    def __init__(self, db: Session, as_role: Switch) -> None:
        self.db, self.as_role = db, as_role

    def file(self, version: str = "3.3.0", *, status: str = "pending", age: str = "1 minute",
             decision: str | None = None) -> int:
        self.as_role(None)
        cls = "never" if status == "refused" else "ask"
        number: int = self.db.execute(text(
            "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
            " policy_class, reason, status, at) VALUES ('release_records', 'payments-gw', :v,"
            " 'release_records:payments-gw@' || CAST(:v AS text), 'roshan', 't1', :cls,"
            " CASE WHEN CAST(:cls AS text) = 'never' THEN 'freeze' ELSE '' END, :status,"
            " now() - CAST(:age AS interval)) RETURNING id"),
            {"v": version, "cls": cls, "status": status, "age": age}).scalar_one()
        if decision:
            self.db.execute(text("INSERT INTO decision (proposal_id, verdict, decided_by, reason)"
                                 " VALUES (:id, :v, 'roshan', '')"), {"id": number, "v": decision})
        return number

    def backdate_executions(self, interval: str = "5 minutes") -> None:
        self.as_role(None)
        self.db.execute(text("UPDATE execution SET at = at - CAST(:i AS interval)"),
                        {"i": interval})

    def as_executor(self) -> Connection:
        self.as_role("thalam_executor")
        return self.db.connection()

    def outcome(self, number: int) -> str | None:
        self.as_role(None)
        found: str | None = self.db.execute(text("SELECT result FROM outcome WHERE proposal_id"
                                                 " = :id"), {"id": number}).scalar_one_or_none()
        return found

    def steps(self, number: int) -> list[tuple[str, str, str]]:
        self.as_role(None)
        rows = self.db.execute(text("SELECT step, result, detail FROM execution WHERE"
                                    " proposal_id = :id ORDER BY id"), {"id": number}).all()
        return [(r[0], r[1], r[2]) for r in rows]


@pytest.fixture
def shop(db: Session, as_role: Switch) -> Shop:
    return Shop(db, as_role)


@pytest.fixture
def pass_of(shop: Shop) -> Callable[..., list[str]]:
    """One executor pass as thalam_executor, against `graph`, returning the report lines."""
    from thalam_executor import run

    def go(writers: object = None, mode: str = "dry-run", graph: Graph | None = None,
           minutes: int = 240, classify: Callable[..., Verdict] = lambda *a, **k: ASK
           ) -> list[str]:
        connection = shop.as_executor()

        @contextmanager
        def begin() -> Iterator[Connection]:
            yield connection

        def read_graph() -> AbstractContextManager[Graph]:
            @contextmanager
            def reading() -> Iterator[Graph]:
                yield graph or graph_with()

            return reading()

        lines = run.run_once(begin, read_graph, writers, mode, minutes, classify)  # type: ignore[arg-type]
        shop.as_role(None)
        return lines

    return go
