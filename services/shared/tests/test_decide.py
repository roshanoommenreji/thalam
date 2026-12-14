"""`make proposals` and `make decide` (SPEC-007-R6). Acts as thalam_approver on the real roles."""
# covers: SPEC-007-R6

from __future__ import annotations

from collections.abc import Callable

import decide
import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

Switch = Callable[[str | None], Session]
MINUTES = 240


def _file(db: Session, version: str = "3.3.0", *, cls: str = "ask", status: str = "pending",
          age: str = "0 minutes") -> int:
    new_id: int = db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, at) VALUES ('release_records', 'payments-gw', :v,"
        " 'release_records:payments-gw@' || CAST(:v AS text), 'roshan', 't1', :cls,"
        " CASE WHEN CAST(:cls AS text) = 'never' THEN 'freeze' ELSE '' END, :status,"
        " now() - CAST(:age AS interval))"
        " RETURNING id"), {"v": version, "cls": cls, "status": status, "age": age}).scalar_one()
    return new_id


def _approver(db: Session, as_role: Switch) -> Connection:
    as_role("thalam_approver")
    return db.connection()


def test_the_list_shows_open_proposals_with_their_class(db: Session, as_role: Switch) -> None:
    open_one = _file(db, "3.3.0")
    _file(db, "3.4.0", cls="never", status="refused")
    _file(db, "3.5.0", age="5 hours")
    rows = decide.listing(_approver(db, as_role), MINUTES)
    assert [(r.number, r.policy_class, r.state) for r in rows] == [(open_one, "ask", "open")]
    assert "payments-gw 3.3.0" in rows[0].line() and "policy ask" in rows[0].line()


def test_all_shows_every_state(db: Session, as_role: Switch) -> None:
    approved, refused, old = _file(db, "3.3.0"), _file(db, "3.4.0", cls="never",
                                                       status="refused"), _file(db, "3.5.0",
                                                                                age="5 hours")
    connection = _approver(db, as_role)
    decide.decide(connection, approved, "approve", "ok", "roshan", MINUTES)
    states = {r.number: r.state for r in decide.listing(connection, MINUTES, everything=True)}
    assert states == {approved: "approved", refused: "refused", old: "expired"}


def test_an_approval_writes_one_decision_with_who_and_why(db: Session, as_role: Switch) -> None:
    number = _file(db)
    done, message = decide.decide(_approver(db, as_role), number, "approve", "scope checked",
                                  "roshan", MINUTES)
    assert done and message == f"proposal {number} approved: payments-gw 3.3.0"
    row = db.execute(text("SELECT verdict, decided_by, reason FROM decision")).one()
    assert tuple(row) == ("approve", "roshan", "scope checked")


def test_a_denial_is_recorded_too(db: Session, as_role: Switch) -> None:
    number = _file(db)
    done, message = decide.decide(_approver(db, as_role), number, "deny", "", "roshan", MINUTES)
    assert done and message.startswith(f"proposal {number} denied")
    assert db.execute(text("SELECT verdict FROM decision")).scalar_one() == "deny"


def test_the_reason_is_one_clean_line_of_at_most_200_characters(db: Session,
                                                                 as_role: Switch) -> None:
    number = _file(db)
    nasty = "line one\n\tline two\x00\x07 " + "x" * 400
    decide.decide(_approver(db, as_role), number, "approve", nasty, "roshan", MINUTES)
    reason = db.execute(text("SELECT reason FROM decision")).scalar_one()
    assert len(reason) == 200 and "\n" not in reason and "\x00" not in reason
    assert reason.startswith("line one line two x")


def test_a_second_decision_is_refused_not_appended(db: Session, as_role: Switch) -> None:
    number = _file(db)
    connection = _approver(db, as_role)
    assert decide.decide(connection, number, "approve", "", "roshan", MINUTES)[0]
    done, message = decide.decide(connection, number, "deny", "changed my mind", "roshan",
                                  MINUTES)
    assert not done and "approved, so it cannot be decided" in message
    assert db.execute(text("SELECT count(*) FROM decision")).scalar_one() == 1


@pytest.mark.parametrize("make, expected", [
    (lambda db: _file(db, cls="never", status="refused"), "refused"),
    (lambda db: _file(db, age="5 hours"), "expired"),
    (lambda db: _file(db, age="239 minutes"), None),  # still open: decidable
])
def test_a_refused_or_expired_proposal_cannot_be_decided(db: Session, as_role: Switch,
                                                          make: Callable[[Session], int],
                                                          expected: str | None) -> None:
    number = make(db)
    done, message = decide.decide(_approver(db, as_role), number, "approve", "", "roshan",
                                  MINUTES)
    if expected is None:
        assert done
    else:
        assert not done and f"is {expected}, so it cannot be decided" in message
        assert db.execute(text("SELECT count(*) FROM decision")).scalar_one() == 0


def test_an_unknown_proposal_and_a_bad_verdict_are_refused(db: Session, as_role: Switch) -> None:
    number = _file(db)
    connection = _approver(db, as_role)
    assert decide.decide(connection, 999999, "approve", "", "roshan", MINUTES) == (
        False, "no proposal 999999")
    assert decide.decide(connection, number, "maybe", "", "roshan", MINUTES)[0] is False


def test_the_database_decides_what_is_expired_not_this_script(db: Session,
                                                               as_role: Switch) -> None:
    number = _file(db, age="30 minutes")
    connection = _approver(db, as_role)
    assert decide.decide(connection, number, "approve", "", "roshan", 10)[1].endswith(
        "so it cannot be decided")  # a shorter window, read in SQL, makes it expired


def test_the_approver_cannot_change_or_remove_a_decision(db: Session, as_role: Switch) -> None:
    number = _file(db)
    connection = _approver(db, as_role)
    decide.decide(connection, number, "approve", "", "roshan", MINUTES)
    for sql in ("UPDATE decision SET verdict = 'deny'", "DELETE FROM decision",
                "INSERT INTO execution (proposal_id, step, result, detail)"
                " VALUES (1, 'jira.create_version', 'done', '')",
                "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by,"
                " thread, policy_class, reason, status) VALUES ('release_records', 'a', '1.0.0',"
                " 'k', 'x', 't', 'ask', '', 'pending')"):
        with pytest.raises(ProgrammingError) as refused, db.begin_nested():
            db.execute(text(sql))
        assert getattr(refused.value.orig, "sqlstate", None) == "42501", sql
