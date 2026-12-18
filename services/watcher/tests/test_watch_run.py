"""Deploy, watch, store and file (SPEC-011-R2, R6, R7)."""
# covers: SPEC-011-R2
# covers: SPEC-011-R6
# covers: SPEC-011-R7

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from thalam_agent.proposals import PostgresProposals
from thalam_shared.graph import Graph
from thalam_shared.graph_read import load_graph
from thalam_watcher import deploy, run
from thalam_watcher.verdict import Period

GOOD = Period(errors=0.01, latency=0.2, traffic=50.0, saturation=0.4, samples=24, expected=24)
BAD = Period(errors=0.12, latency=0.5, traffic=50.0, saturation=0.95, samples=24, expected=24)
BLIND = Period(None, None, None, None, samples=0, expected=24)


class Metrics:
    """The first period asked for is the baseline, the second the observed one."""

    def __init__(self, before: Period = GOOD, after: Period = GOOD) -> None:
        self.periods = [before, after]
        self.asked: list[tuple[str, datetime, int]] = []

    def period(self, component: str, end: datetime, seconds: int) -> Period:
        self.asked.append((component, end, seconds))
        return self.periods[(len(self.asked) - 1) % 2]


def _begin(db: Session) -> AbstractContextManager[Connection]:
    @contextmanager
    def one() -> Iterator[Connection]:
        yield db.connection()

    return one()


def _seed(db: Session, state: str = "change_approved") -> None:
    db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                    " VALUES ('payments-gw', 't', 'service', 'production', '')"))
    db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.2.0'"
                    " FROM component"))
    db.execute(text(
        "INSERT INTO release_event (release_id, kind, state, window_start, window_end, at)"
        " SELECT id, 'state', 'planned', '2026-11-12', '2026-11-12', '2026-11-02' FROM release"))
    if state != "planned":
        db.execute(text("INSERT INTO release_event (release_id, kind, state, at)"
                        " SELECT id, 'state', :s, '2026-11-11' FROM release"), {"s": state})


def _deploy(db: Session) -> int:
    return deploy.deploy(lambda: _begin(db), "payments-gw", "3.2.0", "roshan")


def _age(db: Session, minutes: int) -> None:
    """Pretend the deployment happened `minutes` ago, so the window is already over."""
    db.execute(text("UPDATE deployment SET at = now() - make_interval(mins => :m)"),
               {"m": minutes})


def _watch(db: Session, metrics: Metrics, **more: object) -> run.Watch:
    @contextmanager
    def read_graph() -> Iterator[Graph]:
        with Session(bind=db.connection(), join_transaction_mode="create_savepoint") as session:
            yield load_graph(session)

    return run.Watch(lambda: _begin(db), read_graph, metrics,
                     PostgresProposals(240, lambda: _begin(db)), window_minutes=2,
                     expiry_minutes=240, say=lambda _line: None, **more)  # type: ignore[arg-type]


def _rows(db: Session, sql: str) -> list[tuple[object, ...]]:
    return [tuple(r) for r in db.execute(text(sql))]


def test_deploying_records_it_and_moves_the_release_to_verifying(db: Session) -> None:
    _seed(db)
    number = _deploy(db)
    assert _rows(db, "SELECT id, deployed_by FROM deployment") == [(number, "roshan")]
    assert _rows(db, "SELECT state, source FROM release_event WHERE source = 'runtime'"
                     " ORDER BY at") == [("deploying", "runtime"), ("verifying", "runtime")]


@pytest.mark.parametrize("state", ["planned", "ready", "verifying", "released"])
def test_only_an_approved_change_can_be_deployed(db: Session, state: str) -> None:
    _seed(db, state)
    with pytest.raises(deploy.CannotDeploy):
        _deploy(db)
    assert _rows(db, "SELECT id FROM deployment") == []


def test_deploying_a_release_nobody_knows_is_refused(db: Session) -> None:
    with pytest.raises(deploy.CannotDeploy):
        _deploy(db)


def test_a_healthy_watch_is_stored_and_files_one_close(db: Session) -> None:
    _seed(db)
    _deploy(db)
    _age(db, 10)
    metrics = Metrics()
    got = run.run_watch(_watch(db, metrics), "payments-gw", "3.2.0", "roshan")
    assert got.verdict == "healthy" and got.proposal is not None
    before, after = metrics.asked[0][1], metrics.asked[1][1]
    assert (after - before).total_seconds() == 120 and metrics.asked[0][2] == 120
    assert _rows(db, "SELECT verdict, window_minutes FROM watch_run") == [("healthy", 2)]
    assert len(_rows(db, "SELECT name FROM watch_signal")) == 4
    assert _rows(db, "SELECT kind, watch_run_id, policy_class, status, thread FROM proposal") == [
        ("release_close", got.run_id, "ask", "pending", "watch")]


def test_a_degraded_watch_files_a_close_with_issues(db: Session) -> None:
    _seed(db)
    _deploy(db)
    _age(db, 10)
    got = run.run_watch(_watch(db, Metrics(after=BAD)), "payments-gw", "3.2.0", "roshan")
    assert got.verdict == "degraded"
    assert _rows(db, "SELECT kind, status FROM proposal") == [("release_close_issues", "pending")]


def test_a_blind_watch_is_stored_and_files_nothing(db: Session) -> None:
    _seed(db)
    _deploy(db)
    _age(db, 10)
    got = run.run_watch(_watch(db, Metrics(after=BLIND)), "payments-gw", "3.2.0", "roshan")
    assert (got.verdict, got.proposal) == ("unknown", None)
    assert _rows(db, "SELECT verdict FROM watch_run") == [("unknown",)]
    assert _rows(db, "SELECT id FROM proposal") == []


def test_watching_again_while_a_close_is_open_files_no_second(db: Session) -> None:
    _seed(db)
    _deploy(db)
    _age(db, 10)
    first = run.run_watch(_watch(db, Metrics()), "payments-gw", "3.2.0", "roshan")
    again = run.run_watch(_watch(db, Metrics(after=BAD)), "payments-gw", "3.2.0", "roshan")
    assert again.proposal is None and str(first.proposal) in again.note
    assert len(_rows(db, "SELECT id FROM watch_run")) == 2
    assert len(_rows(db, "SELECT id FROM proposal")) == 1


def test_it_waits_out_the_window_before_reading(db: Session) -> None:
    _seed(db)
    _deploy(db)  # just now: two minutes are left
    metrics, naps = Metrics(), []

    def nap(seconds: float) -> None:
        naps.append(seconds)
        assert metrics.asked == []
        _age(db, 3)

    run.run_watch(_watch(db, metrics, sleep=nap), "payments-gw", "3.2.0", "roshan")
    assert naps == [30] and len(metrics.asked) == 2


def test_a_release_that_was_not_deployed_cannot_be_watched(db: Session) -> None:
    _seed(db, "verifying")  # its history says verifying, but nothing records a deployment
    with pytest.raises(run.CannotWatch):
        run.run_watch(_watch(db, Metrics()), "payments-gw", "3.2.0", "roshan")
    assert _rows(db, "SELECT id FROM watch_run") == []


def test_the_watcher_names_no_write_setting() -> None:
    folder = Path(__file__).resolve().parents[1] / "thalam_watcher"
    assert not [p.name for p in folder.glob("*.py") if "_WRITE_" in p.read_text("utf-8")]
