"""The three watch tables and what a close proposal needs (SPEC-011-R6, R12).

Append-only by grants (test_exact_grants.py lists them). This file shows the shape and the rules the
database holds, whoever writes.
"""
# covers: SPEC-011-R6
# covers: SPEC-011-R12

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

Switch = Callable[[str | None], Session]


def _release(db: Session) -> int:
    db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                    " VALUES ('payments-gw', 't', 'service', 'production', '')"))
    db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.2.0'"
                    " FROM component WHERE name = 'payments-gw'"))
    return int(db.execute(text("SELECT id FROM release")).scalar_one())


def _run(db: Session, verdict: str = "healthy", window: int = 15) -> int:
    deployment = db.execute(text(
        "INSERT INTO deployment (release_id, deployed_by) VALUES (:r, 'tester') RETURNING id"),
        {"r": _release(db)}).scalar_one()
    return int(db.execute(text(
        "INSERT INTO watch_run (deployment_id, verdict, window_minutes)"
        " VALUES (:d, :v, :w) RETURNING id"),
        {"d": deployment, "v": verdict, "w": window}).scalar_one())


def _signal(db: Session, run_id: int, name: str = "errors", result: str = "pass") -> None:
    db.execute(text(
        "INSERT INTO watch_signal (watch_run_id, name, baseline, observed, result)"
        " VALUES (:w, :n, 0.01, NULL, :s)"), {"w": run_id, "n": name, "s": result})


PROPOSE = text(
    "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
    " policy_class, reason, status, check_run_id, watch_run_id)"
    " VALUES (:kind, 'payments-gw', '3.2.0', 'k', 'watcher', 'watch', 'ask', '', 'pending',"
    " NULL, :run)")


def test_a_run_has_one_row_per_signal(db: Session) -> None:
    run = _run(db)
    for name in ("errors", "latency", "traffic", "saturation"):
        _signal(db, run, name)
    with pytest.raises(IntegrityError), db.begin_nested():
        _signal(db, run, "errors")


@pytest.mark.parametrize(("verdict", "window"),
                         [("fine", 15), ("healthy", 1), ("healthy", 1441)])
def test_a_run_needs_a_known_verdict_and_a_sane_window(db: Session, verdict: str,
                                                       window: int) -> None:
    with pytest.raises(IntegrityError), db.begin_nested():
        _run(db, verdict, window)


@pytest.mark.parametrize(("name", "result"), [("cpu", "pass"), ("errors", "maybe")])
def test_a_signal_is_one_of_four_and_has_a_known_result(db: Session, name: str,
                                                        result: str) -> None:
    run = _run(db)
    with pytest.raises(IntegrityError), db.begin_nested():
        _signal(db, run, name, result)


@pytest.mark.parametrize("kind", ["release_close", "release_close_issues"])
def test_a_close_proposal_cites_a_watch_run_and_nothing_else_does(db: Session,
                                                                  kind: str) -> None:
    run = _run(db)
    db.execute(PROPOSE, {"kind": kind, "run": run})
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(PROPOSE, {"kind": kind, "run": None})
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(PROPOSE, {"kind": "release_records", "run": run})


@pytest.mark.parametrize("step", ["jira.release_version", "servicenow.close_change",
                                  "rollback.recommend"])
def test_the_close_steps_may_be_recorded(db: Session, step: str) -> None:
    run = _run(db)
    db.execute(PROPOSE, {"kind": "release_close", "run": run})
    db.execute(text("INSERT INTO execution (proposal_id, step, result, detail)"
                    " SELECT id, :s, 'done', 'x' FROM proposal"), {"s": step})


def test_the_watcher_writes_its_runs_and_cannot_change_a_release(as_role: Switch) -> None:
    db = as_role(None)
    run = _run(db)
    as_role("thalam_watcher")
    _signal(db, run)
    db.execute(PROPOSE, {"kind": "release_close", "run": run})
    for sql in ("INSERT INTO deployment (release_id, deployed_by) SELECT id, 'x' FROM release",
                "INSERT INTO release_event (release_id, kind, state, at)"
                " SELECT id, 'state', 'released', now() FROM release"):
        with pytest.raises(ProgrammingError, match="permission denied"), db.begin_nested():
            db.execute(text(sql))


def test_an_event_is_from_the_files_unless_it_says_otherwise(db: Session) -> None:
    release = _release(db)
    add = ("INSERT INTO release_event (release_id, kind, state, at, source)"
           " VALUES (:r, 'state', 'verifying', clock_timestamp(), :s)")
    db.execute(text("INSERT INTO release_event (release_id, kind, state, at)"
                    " VALUES (:r, 'state', 'scoped', now())"), {"r": release})
    db.execute(text(add), {"r": release, "s": "runtime"})
    assert [s for (s,) in db.execute(text("SELECT source FROM release_event ORDER BY at"))] == [
        "files", "runtime"]
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text(add), {"r": release, "s": "guess"})
