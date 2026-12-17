"""Four-eyes: the person who filed a proposal cannot decide it (SPEC-008-R4, R6).

One code path serves `make decide` and the Slack approver, so the rule is tested here once, on the
real roles. `filed_by` is the identity string; the decider's identity is compared to it exactly.
"""
# covers: SPEC-008-R4, SPEC-008-R6

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from thalam_shared import decisions

Switch = Callable[[str | None], Session]
MINUTES = 240


def _file(db: Session, filed_by: str = "bob", age: str = "0 minutes") -> int:
    new_id: int = db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, at) VALUES ('release_records', 'payments-gw', '3.3.0',"
        " 'release_records:payments-gw@3.3.0', :by, 't1', 'ask', '', 'pending',"
        " now() - CAST(:age AS interval)) RETURNING id"),
        {"by": filed_by, "age": age}).scalar_one()
    return new_id


def _approver(db: Session, as_role: Switch) -> Connection:
    return as_role("thalam_approver").connection()


def _decisions(db: Session, number: int) -> list[tuple[str, str, str]]:
    rows = db.execute(text("SELECT verdict, decided_by, reason FROM decision"
                           " WHERE proposal_id = :p"), {"p": number})
    return [(v, who, why) for v, who, why in rows]


def test_the_filer_cannot_decide_their_own_proposal(db: Session, as_role: Switch) -> None:
    number = _file(db, "bob")
    done, message = decisions.decide(_approver(db, as_role), number, "approve", "", "bob",
                                     MINUTES)
    assert done is False and "four-eyes" in message
    assert _decisions(as_role(None), number) == []


def test_four_eyes_is_the_default_so_the_filer_is_refused_without_asking(
        db: Session, as_role: Switch) -> None:
    number = _file(db, "bob")
    done, _ = decisions.decide(_approver(db, as_role), number, "deny", "", "bob", MINUTES)
    assert done is False


def test_someone_else_may_decide(db: Session, as_role: Switch) -> None:
    number = _file(db, "bob")
    done, _ = decisions.decide(_approver(db, as_role), number, "approve", "checked scope", "alice",
                               MINUTES)
    assert done is True
    assert _decisions(as_role(None), number) == [("approve", "alice", "checked scope")]


def test_with_four_eyes_off_the_filer_may_decide_and_the_record_says_so(
        db: Session, as_role: Switch) -> None:
    number = _file(db, "bob")
    done, _ = decisions.decide(_approver(db, as_role), number, "approve", "", "bob", MINUTES,
                               four_eyes=False)
    assert done is True
    assert _decisions(as_role(None), number) == [("approve", "bob", "four-eyes off")]


def test_the_reason_keeps_the_note_even_when_it_is_long(db: Session, as_role: Switch) -> None:
    number = _file(db, "bob")
    decisions.decide(_approver(db, as_role), number, "approve", "x" * 500, "bob", MINUTES,
                     four_eyes=False)
    [(_, _, reason)] = _decisions(as_role(None), number)
    assert reason.endswith("; four-eyes off") and len(reason) <= 200


def test_a_different_person_with_four_eyes_off_gets_no_note(db: Session,
                                                            as_role: Switch) -> None:
    number = _file(db, "bob")
    decisions.decide(_approver(db, as_role), number, "approve", "ok", "alice", MINUTES,
                     four_eyes=False)
    assert _decisions(as_role(None), number) == [("approve", "alice", "ok")]


@pytest.mark.parametrize("user", ["Bob", "bob ", "bob2", ""])
def test_the_comparison_is_exact_not_fuzzy(db: Session, as_role: Switch, user: str) -> None:
    """A near match is a different identity: the rule is about the string `filed_by` holds."""
    number = _file(db, "bob")
    done, _ = decisions.decide(_approver(db, as_role), number, "approve", "", user, MINUTES)
    assert done is True


def test_an_expired_proposal_is_refused_before_four_eyes_is_asked(db: Session,
                                                                  as_role: Switch) -> None:
    number = _file(db, "bob", age="5 hours")
    done, message = decisions.decide(_approver(db, as_role), number, "approve", "", "alice",
                                     MINUTES)
    assert done is False and message.endswith("so it cannot be decided")
