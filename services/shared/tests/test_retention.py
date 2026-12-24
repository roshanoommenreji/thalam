# covers: SPEC-019-R6, SPEC-019-R7, SPEC-019-R8
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from thalam_shared.retention import MARKER, Policy, policy_from_settings, preview, purge

Switch = Callable[[str | None], Session]
POLICY = Policy(text_days=30, record_days=365)


def _audit(db: Session, who: str, question: str, days: int, thread: str = "t1") -> None:
    db.execute(text(
        "INSERT INTO audit_event (at, actor, thread, question, lookup, component, version,"
        " outcome, verdict, model) VALUES (now() - make_interval(days => :d), :who, :t, :q,"
        " 'none', '', '', 'answered', '-', 'm')"),
        {"d": days, "who": who, "t": thread, "q": question})


def _proposal(db: Session, version: str, days: int) -> int:
    new_id: int = db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, at) VALUES ('release_records', 'payments-gw', :v,"
        " 'k-' || :v, 'bob', 't1', 'ask', '', 'pending', now() - make_interval(days => :d))"
        " RETURNING id"), {"v": version, "d": days}).scalar_one()
    db.execute(text("INSERT INTO decision (proposal_id, verdict, decided_by, reason)"
                    " VALUES (:p, 'approve', 'alice', '')"), {"p": new_id})
    return new_id


def _checkpoint(db: Session, thread_id: str) -> None:
    db.execute(text("INSERT INTO agent.checkpoints (thread_id, checkpoint_ns, checkpoint_id,"
                    " checkpoint) VALUES (:t, '', 'c1', '{}'::jsonb)"), {"t": thread_id})
    db.execute(text("INSERT INTO agent.checkpoint_writes (thread_id, checkpoint_ns, checkpoint_id,"
                    " task_id, idx, channel, blob) VALUES (:t, '', 'c1', 'k', 0, 'q', '\\x00')"),
               {"t": thread_id})
    db.execute(text("INSERT INTO agent.checkpoint_blobs (thread_id, checkpoint_ns, channel,"
                    " version, type, blob) VALUES (:t, '', 'q', '1', 'x', '\\x00')"),
               {"t": thread_id})


def _begin(db: Session, as_role: Switch) -> Callable[[], object]:
    @contextmanager
    def begin() -> Iterator[Connection]:
        yield as_role("thalam_purger").connection()
    return begin


def _seed(db: Session) -> int:
    _audit(db, "u1", "old words", 40, "old")  # past the text clock, inside the record clock
    _audit(db, "u1", "young words", 2, "new")
    _audit(db, "u2", "ancient words", 400, "ancient")  # past both
    _checkpoint(db, "u1:old")
    _checkpoint(db, "u1:new")
    _checkpoint(db, "u1:nobody-audited")
    old = _proposal(db, "1.0.0", 400)
    _proposal(db, "2.0.0", 5)
    return old


def test_old_text_is_purged_and_young_rows_stay(db: Session, as_role: Switch) -> None:
    old = _seed(db)
    counts = purge(_begin(db, as_role), POLICY)  # type: ignore[arg-type]
    as_role(None)
    assert (counts.questions, counts.threads, counts.audit, counts.proposals) == (2, 1, 1, 1)
    rows: dict[str, str] = dict(db.execute(text("SELECT thread, question FROM audit_event"
                                " WHERE lookup <> 'retention'")).all())
    assert rows == {"old": MARKER, "new": "young words"}  # the ancient row is gone, not marked
    threads = {t for (t,) in db.execute(text("SELECT thread_id FROM agent.checkpoints"
                                                  " WHERE thread_id LIKE 'u1:%'"))}
    assert threads == {"u1:new", "u1:nobody-audited"}  # no audit row: left alone, never guessed at
    for table in ("checkpoint_writes", "checkpoint_blobs"):
        found = db.execute(text(f"SELECT thread_id FROM agent.{table}"
                                " WHERE thread_id LIKE 'u1:%'"))
        left = {t for (t,) in found}
        assert left == {"u1:new", "u1:nobody-audited"}, table
    assert db.execute(text("SELECT count(*) FROM proposal")).scalar_one() == 1
    assert db.execute(text("SELECT count(*) FROM decision WHERE proposal_id = :p"),
                      {"p": old}).scalar_one() == 0  # the chain went with its proposal
    assert db.execute(text("SELECT count(*) FROM decision")).scalar_one() == 1


def test_a_second_purge_finds_nothing_more(db: Session, as_role: Switch) -> None:
    _seed(db)
    begin = _begin(db, as_role)
    purge(begin, POLICY)  # type: ignore[arg-type]
    again = purge(begin, POLICY)  # type: ignore[arg-type]
    assert again.total() == 0
    as_role(None)
    assert db.execute(text("SELECT count(*) FROM audit_event WHERE lookup = 'retention'")
                      ).scalar_one() == 1  # one row for the purge that did something, none for this


def test_dry_run_changes_nothing_and_a_real_run_leaves_one_audit_row(
        db: Session, as_role: Switch) -> None:
    _seed(db)
    before = db.execute(text("SELECT count(*) FROM audit_event")).scalar_one()
    would = preview(_begin(db, as_role), POLICY)  # type: ignore[arg-type]
    as_role(None)
    assert (would.questions, would.threads, would.audit, would.proposals) == (2, 1, 1, 1)
    assert db.execute(text("SELECT count(*) FROM audit_event")).scalar_one() == before
    assert db.execute(text("SELECT count(*) FROM proposal")).scalar_one() == 2
    assert db.execute(text("SELECT count(*) FROM agent.checkpoints"
                                  " WHERE thread_id LIKE 'u1:%'")).scalar_one() == 3
    purge(_begin(db, as_role), POLICY)  # type: ignore[arg-type]
    as_role(None)
    row = db.execute(text("SELECT actor, verdict, question FROM audit_event"
                          " WHERE lookup = 'retention'")).one()
    assert row.actor == "retention" and row.question == "retention purge"
    assert row.verdict == "purged: questions 2, chat threads 1, audit rows 1, proposals 1"


def test_the_purge_role_is_narrow(db: Session, as_role: Switch) -> None:
    _seed(db)
    as_role("thalam_purger")
    refused = (
        "UPDATE audit_event SET actor = 'x'",  # only the question may change
        "UPDATE audit_event SET question = 'x', verdict = 'y'",
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status) VALUES ('release_records', 'a', '1.0.0', 'k', 'b', 't',"
        " 'ask', '', 'pending')",
        "UPDATE proposal SET reason = 'x'",
        "SELECT reason FROM proposal",  # it reads an id and a time, not the proposal's words
        "SELECT verdict FROM decision",
        "SELECT * FROM component",  # nothing in the graph
        "DELETE FROM component",
        "DELETE FROM model_call",
        "DELETE FROM alert_state",
        "DELETE FROM watch_run",
        "SELECT * FROM audit_event",  # not the verdicts, outcomes or screen it has no use for
        "UPDATE agent.checkpoints SET type = 'x'",
        "INSERT INTO agent.checkpoints (thread_id, checkpoint_id, checkpoint)"
        " VALUES ('a', 'b', '{}'::jsonb)",
        "TRUNCATE audit_event",
    )
    for sql in refused:
        with pytest.raises(DBAPIError) as caught, db.begin_nested():
            db.execute(text(sql))
        assert getattr(caught.value.orig, "sqlstate", None) == "42501", sql
    as_role(None)
    # and the others gained nothing: no other role can delete an audit row or a proposal
    for role in ("thalam_agent", "thalam_approver", "thalam_executor", "thalam_watcher"):
        as_role(role)
        for sql in ("DELETE FROM audit_event", "DELETE FROM proposal",
                    "UPDATE audit_event SET question = 'x'"):
            with pytest.raises(DBAPIError) as caught, db.begin_nested():
                db.execute(text(sql))
            assert getattr(caught.value.orig, "sqlstate", None) == "42501", (role, sql)
        as_role(None)


def test_a_retention_of_zero_or_a_record_clock_shorter_than_the_text_clock_is_refused() -> None:
    for text_days, record_days in ((0, 365), (30, 0), (-1, 5), (400, 365)):
        with pytest.raises(ValueError):
            Policy(text_days, record_days)


def test_settings_default_and_are_checked() -> None:
    def read_none(name: str) -> str:
        from thalam_shared.env import MissingSetting
        raise MissingSetting(name)

    assert policy_from_settings(read_none) == Policy(30, 365)
    good = {"RETENTION_TEXT_DAYS": "7", "RETENTION_RECORD_DAYS": "90"}
    assert policy_from_settings(good.__getitem__) == Policy(7, 90)
    bad = {"RETENTION_TEXT_DAYS": "soon", "RETENTION_RECORD_DAYS": "9"}
    with pytest.raises(ValueError):
        policy_from_settings(bad.__getitem__)
