"""The agent's database sink files one proposal, once, and can do nothing else to the chain
(SPEC-007-R2, R3). Runs the real roles script, then acts as thalam_agent."""
# covers: SPEC-007-R2, SPEC-007-R3

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from thalam_agent.proposals import Filed, PostgresProposals
from thalam_shared.policy import Verdict
from thalam_shared.proposals import ReleaseRecords

Switch = Callable[[str | None], Session]
RECORD = ReleaseRecords("payments-gw", "3.3.0")
ASK = Verdict(klass="ask", reason="")
NEVER = Verdict(klass="never", reason="freeze")


def _sink(db: Session, minutes: int = 240) -> PostgresProposals:
    @contextmanager
    def transaction() -> Iterator[Connection]:
        yield db.connection()  # the test's own transaction, so nothing persists

    return PostgresProposals(minutes, transaction)


def test_a_proposal_is_filed_with_what_the_code_knows(db: Session, as_role: Switch) -> None:
    as_role("thalam_agent")
    filed = _sink(db).file(RECORD, ASK, "roshan", "t1")
    assert filed == Filed(filed.number, existing=False, refused=False)
    row = db.execute(text("SELECT kind, component, version, idempotency_key, filed_by, thread,"
                          " policy_class, reason, status FROM proposal")).one()
    assert tuple(row) == ("release_records", "payments-gw", "3.3.0",
                          "release_records:payments-gw@3.3.0", "roshan", "t1", "ask", "",
                          "pending")


def test_a_never_proposal_is_filed_refused(db: Session, as_role: Switch) -> None:
    as_role("thalam_agent")
    filed = _sink(db).file(RECORD, NEVER, "roshan", "t1")
    assert filed.refused and not filed.existing
    row = db.execute(text("SELECT policy_class, reason, status FROM proposal")).one()
    assert tuple(row) == ("never", "freeze", "refused")


def test_the_same_release_is_not_filed_twice(db: Session, as_role: Switch) -> None:
    as_role("thalam_agent")
    sink = _sink(db)
    first = sink.file(RECORD, ASK, "roshan", "t1")
    again = sink.file(RECORD, ASK, "someone-else", "t2")
    assert again == Filed(first.number, existing=True, refused=False)
    assert db.execute(text("SELECT count(*) FROM proposal")).scalar_one() == 1
    other = sink.file(ReleaseRecords("payments-gw", "3.3.1"), ASK, "roshan", "t1")
    assert other.number != first.number and not other.existing


def test_an_old_proposal_does_not_block_a_new_one(db: Session, as_role: Switch) -> None:
    as_role("thalam_agent")
    sink = _sink(db)
    first = sink.file(RECORD, ASK, "roshan", "t1")
    as_role(None)  # only the owner may rewrite history, and only a test would
    db.execute(text("UPDATE proposal SET at = now() - interval '5 hours'"))
    as_role("thalam_agent")
    second = sink.file(RECORD, ASK, "roshan", "t1")
    assert second.number != first.number and not second.existing


def test_the_window_is_the_one_the_setting_gives(db: Session, as_role: Switch) -> None:
    as_role("thalam_agent")
    first = _sink(db, minutes=1).file(RECORD, ASK, "roshan", "t1")
    as_role(None)
    db.execute(text("UPDATE proposal SET at = now() - interval '2 minutes'"))
    as_role("thalam_agent")
    assert _sink(db, minutes=1).file(RECORD, ASK, "roshan", "t1").number != first.number


@pytest.mark.parametrize("sql", [
    "INSERT INTO decision (proposal_id, verdict, decided_by, reason)"
    " VALUES (1, 'approve', 'agent', '')",
    "INSERT INTO execution (proposal_id, step, result, detail)"
    " VALUES (1, 'jira.create_version', 'done', '')",
    "INSERT INTO outcome (proposal_id, result) VALUES (1, 'done')",
    # It may read `outcome` (SPEC-008-R9: the resumer wakes a paused chat), and only that.
    "SELECT * FROM decision", "SELECT * FROM execution",
    "UPDATE proposal SET status = 'pending'", "DELETE FROM proposal", "TRUNCATE proposal",
])
def test_the_agent_cannot_decide_execute_or_rewrite(db: Session, as_role: Switch,
                                                     sql: str) -> None:
    as_role("thalam_agent")
    _sink(db).file(RECORD, ASK, "roshan", "t1")
    with pytest.raises(ProgrammingError) as refused, db.begin_nested():
        db.execute(text(sql))
    assert getattr(refused.value.orig, "sqlstate", None) == "42501"  # insufficient_privilege


def test_the_agent_may_read_an_outcome_and_only_read_it(db: Session, as_role: Switch) -> None:
    # covers: SPEC-008-R9
    as_role("thalam_agent")
    db.execute(text("SELECT * FROM outcome")).all()
    for sql in ("INSERT INTO outcome (proposal_id, result) VALUES (1, 'done')",
                "UPDATE outcome SET result = 'done'", "DELETE FROM outcome"):
        with pytest.raises(ProgrammingError) as refused, db.begin_nested():
            db.execute(text(sql))
        assert getattr(refused.value.orig, "sqlstate", None) == "42501"
