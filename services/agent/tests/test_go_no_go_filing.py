"""Filing a go or no-go through the agent's sink: it cites a run, the policy decides, and the same
run is one proposal (SPEC-009-R9)."""
# covers: SPEC-009-R9

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from thalam_agent.proposals import PostgresProposals
from thalam_shared.policy import CheckInput, Verdict, classify
from thalam_shared.proposals import STEP_GO, GoNoGo, ReleaseRecords

Switch = Callable[[str | None], Session]
ASK = Verdict(klass="ask", reason="")


def _sink(db: Session) -> PostgresProposals:
    @contextmanager
    def transaction() -> Iterator[Connection]:
        yield db.connection()

    return PostgresProposals(240, transaction)


def _run(db: Session, verdict: str = "go") -> int:
    db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                    " VALUES ('payments-gw', 't', 'service', 'production', '')"
                    " ON CONFLICT DO NOTHING"))
    db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.3.0' FROM component"
                    " ON CONFLICT DO NOTHING"))
    return int(db.execute(text(
        "INSERT INTO check_run (release_id, verdict, source, requested_by)"
        " SELECT id, :v, 'seeded', 'x' FROM release RETURNING id"), {"v": verdict}).scalar_one())


def _rows(db: Session) -> list[tuple[str, int | None, str, str]]:
    rows = db.execute(text("SELECT kind, check_run_id, policy_class, status FROM proposal"
                           " ORDER BY id"))
    return [tuple(r) for r in rows]


def test_a_go_on_a_clean_run_is_filed_pending_and_cites_the_run(db: Session,
                                                                as_role: Switch) -> None:
    run = _run(db)
    as_role("thalam_agent")
    verdict = classify(STEP_GO, "ready", False, check=CheckInput("go", "go", True))
    filed = _sink(db).file(GoNoGo("payments-gw", "3.3.0", "go", run), verdict, "roshan", "t1")
    assert not filed.refused and not filed.existing
    assert _rows(db) == [("release_go", run, "ask", "pending")]


def test_a_go_on_a_failing_run_is_filed_refused_and_cannot_be_approved(db: Session,
                                                                       as_role: Switch) -> None:
    run = _run(db, "no-go")
    as_role("thalam_agent")
    verdict = classify(STEP_GO, "ready", False, check=CheckInput("go", "no-go", True))
    filed = _sink(db).file(GoNoGo("payments-gw", "3.3.0", "go", run), verdict, "roshan", "t1")
    assert filed.refused
    assert _rows(db) == [("release_go", run, "never", "refused")]
    assert db.execute(text("SELECT reason FROM proposal")).scalar_one() == "check_blocking"


def test_a_go_on_a_stale_run_is_refused_for_age(db: Session, as_role: Switch) -> None:
    run = _run(db)
    as_role("thalam_agent")
    verdict = classify(STEP_GO, "ready", False, check=CheckInput("go", "go", False))
    _sink(db).file(GoNoGo("payments-gw", "3.3.0", "go", run), verdict, "roshan", "t1")
    assert db.execute(text("SELECT reason FROM proposal")).scalar_one() == "check_stale"


def test_a_no_go_is_filed_pending_even_on_a_failing_run(db: Session, as_role: Switch) -> None:
    run = _run(db, "no-go")
    as_role("thalam_agent")
    verdict = classify(STEP_GO, "ready", False, check=CheckInput("no-go", "no-go", True))
    _sink(db).file(GoNoGo("payments-gw", "3.3.0", "no-go", run), verdict, "roshan", "t1")
    assert _rows(db) == [("release_no_go", run, "ask", "pending")]


def test_the_same_run_asked_twice_is_one_proposal_and_a_new_run_is_a_new_one(
        db: Session, as_role: Switch) -> None:
    first_run = _run(db, "no-go")
    as_role("thalam_agent")
    sink = _sink(db)
    refused = Verdict(klass="never", reason="check_blocking")
    one = sink.file(GoNoGo("payments-gw", "3.3.0", "go", first_run), refused, "roshan", "t1")
    again = sink.file(GoNoGo("payments-gw", "3.3.0", "go", first_run), refused, "roshan", "t2")
    assert again.existing and again.number == one.number
    as_role(None)
    second_run = _run(db)  # the release was fixed and re-run
    as_role("thalam_agent")
    later = sink.file(GoNoGo("payments-gw", "3.3.0", "go", second_run), ASK, "roshan", "t1")
    assert not later.existing and not later.refused and later.number != one.number


def test_a_release_records_proposal_still_files_with_no_run(db: Session, as_role: Switch) -> None:
    as_role("thalam_agent")
    _sink(db).file(ReleaseRecords("payments-gw", "3.3.0"), ASK, "roshan", "t1")
    assert _rows(db) == [("release_records", None, "ask", "pending")]
