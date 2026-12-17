"""check_run, check_result, release_evidence: the readiness gate's tables (SPEC-009-R1, R2).

Append-only by grants (test_exact_grants.py lists them). This file shows the shape, the one-result-
per-check rule, the two proposal kinds that must cite a run, and what each role can do with them.
The table is `check_run`, not `check`: `check` is a reserved word in SQL.
"""
# covers: SPEC-009-R1, SPEC-009-R2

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
    db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.3.0'"
                    " FROM component WHERE name = 'payments-gw'"))
    return int(db.execute(text("SELECT id FROM release")).scalar_one())


def _run(db: Session, release_id: int, verdict: str = "go") -> int:
    return int(db.execute(text(
        "INSERT INTO check_run (release_id, verdict, source, requested_by)"
        " VALUES (:r, :v, 'seeded', 'tester') RETURNING id"),
        {"r": release_id, "v": verdict}).scalar_one())


def _result(db: Session, run_id: int, name: str = "ci_green", severity: str = "blocking",
            result: str = "pass", reason: str = "ok", evidence: str = "run-41") -> None:
    db.execute(text(
        "INSERT INTO check_result (check_run_id, name, severity, result, reason, evidence)"
        " VALUES (:c, :n, :s, :r, :w, :e)"),
        {"c": run_id, "n": name, "s": severity, "r": result, "w": reason, "e": evidence})


def _proposal(db: Session, kind: str, run_id: int | None) -> None:
    db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, check_run_id)"
        " VALUES (:k, 'payments-gw', '3.3.0', :key, 'tester', 't1', 'ask', '', 'pending', :c)"),
        {"k": kind, "key": f"{kind}:payments-gw@3.3.0", "c": run_id})


def test_a_run_and_its_results_can_be_recorded(db: Session) -> None:
    run = _run(db, _release(db))
    _result(db, run)
    assert db.execute(text("SELECT at IS NOT NULL FROM check_run WHERE id = :i"),
                      {"i": run}).scalar_one()


def test_one_result_per_check_per_run(db: Session) -> None:
    run = _run(db, _release(db))
    _result(db, run, "ci_green")
    with pytest.raises(IntegrityError), db.begin_nested():
        _result(db, run, "ci_green")
    _result(db, run, "scope_done")  # another check is fine


@pytest.mark.parametrize("over", [
    {"name": "vibes"},                         # twelve names only
    {"severity": "scary"},
    {"result": "perhaps"},
    {"reason": "Some Free Text, with spaces"},  # a fixed word, never prose
    {"evidence": "x" * 61},
    {"evidence": "a b; drop table proposal"},
])
def test_the_database_refuses_what_a_check_would_never_write(db: Session,
                                                             over: dict[str, str]) -> None:
    run = _run(db, _release(db))
    with pytest.raises(IntegrityError), db.begin_nested():
        _result(db, run, **over)


def test_a_verdict_is_go_or_no_go(db: Session) -> None:
    release = _release(db)
    with pytest.raises(IntegrityError), db.begin_nested():
        _run(db, release, "maybe")


def test_evidence_is_five_kinds_of_short_fixed_words(db: Session) -> None:
    release = _release(db)
    for kind, value in (("ci", "passed"), ("scan", "0"), ("image", "signed"),
                        ("sbom", "present"), ("rollback", "present")):
        db.execute(text("INSERT INTO release_evidence (release_id, kind, value, ref)"
                        " VALUES (:r, :k, :v, 'run-41')"), {"r": release, "k": kind, "v": value})
    for kind, value in (("coverage", "high"), ("ci", "Passed With Notes")):
        with pytest.raises(IntegrityError), db.begin_nested():
            db.execute(text("INSERT INTO release_evidence (release_id, kind, value, ref)"
                            " VALUES (:r, :k, :v, '')"), {"r": release, "k": kind, "v": value})


@pytest.mark.parametrize("kind", ["release_go", "release_no_go"])
def test_a_go_or_no_go_proposal_must_cite_a_run(db: Session, kind: str) -> None:
    run = _run(db, _release(db))
    _proposal(db, kind, run)
    with pytest.raises(IntegrityError), db.begin_nested():
        _proposal(db, kind, None)


def test_a_release_records_proposal_cites_no_run(db: Session) -> None:
    run = _run(db, _release(db))
    _proposal(db, "release_records", None)
    with pytest.raises(IntegrityError), db.begin_nested():
        _proposal(db, "release_records", run)


def test_the_executor_may_record_a_go_step(db: Session) -> None:
    run = _run(db, _release(db))
    _proposal(db, "release_go", run)
    number = db.execute(text("SELECT id FROM proposal")).scalar_one()
    db.execute(text("INSERT INTO execution (proposal_id, step, result, detail)"
                    " VALUES (:p, 'go.record', 'done', 'go recorded')"), {"p": number})


def _may(db: Session, as_role: Switch, role: str, sql: str) -> bool:
    try:
        with db.begin_nested():
            as_role(role)
            db.execute(text(sql))
        return True
    except ProgrammingError as exc:
        assert getattr(exc.orig, "sqlstate", None) == "42501", exc  # insufficient_privilege
        return False
    finally:
        as_role(None)


def test_each_role_may_only_do_its_part(db: Session, as_role: Switch) -> None:
    run = _run(db, _release(db))
    _result(db, run)
    # the checker appends runs and results, reads the graph and evidence, and reads nothing else new
    assert _may(db, as_role, "thalam_checker", "SELECT count(*) FROM release_evidence")
    assert _may(db, as_role, "thalam_checker",
                "INSERT INTO check_run (release_id, verdict, source, requested_by)"
                " SELECT id, 'go', 'seeded', 'x' FROM release LIMIT 1")
    assert not _may(db, as_role, "thalam_checker", "SELECT count(*) FROM proposal")
    assert not _may(db, as_role, "thalam_checker", "INSERT INTO release_evidence DEFAULT VALUES")
    # the agent, approver and executor read runs and cannot write them
    for role in ("thalam_agent", "thalam_approver", "thalam_executor"):
        assert _may(db, as_role, role, "SELECT count(*) FROM check_run"), role
        assert not _may(db, as_role, role, "INSERT INTO check_run DEFAULT VALUES"), role
    assert _may(db, as_role, "thalam_agent", "SELECT count(*) FROM check_result")
    assert not _may(db, as_role, "thalam_agent", "INSERT INTO check_result DEFAULT VALUES")
    # nobody updates or deletes any of the three
    for table in ("check_run", "check_result", "release_evidence"):
        for role in ("thalam_checker", "thalam_loader", "thalam_agent", "thalam_executor"):
            assert not _may(db, as_role, role, f"DELETE FROM {table}"), (role, table)
            assert not _may(db, as_role, role, f"TRUNCATE {table}"), (role, table)
