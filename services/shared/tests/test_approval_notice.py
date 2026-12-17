"""approval_notice: what the approver has said in Slack, written once each (SPEC-008-R1, R2).

Append-only by grants (test_exact_grants.py lists them); this file shows the shape, the one-of-each
rule that stops a restart from sending a second card, and what each role can and cannot do with it.
"""
# covers: SPEC-008-R1, SPEC-008-R2

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

Switch = Callable[[str | None], Session]
TS = "1700000000.000100"


def _proposal(db: Session) -> int:
    new_id: int = db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status) VALUES ('release_records', 'payments-gw', '3.3.0',"
        " 'release_records:payments-gw@3.3.0', 'tester', 't1', 'ask', '', 'pending')"
        " RETURNING id")).scalar_one()
    return new_id


def _notice(db: Session, number: int, kind: str = "card", channel: str = "C0TEST",
            ts: str = TS) -> None:
    db.execute(text("INSERT INTO approval_notice (proposal_id, kind, channel, message_ts)"
                    " VALUES (:p, :k, :c, :t)"), {"p": number, "k": kind, "c": channel, "t": ts})


@pytest.mark.parametrize("kind", ["card", "reminder", "escalation", "expired", "final"])
def test_every_kind_can_be_recorded_once_per_proposal(db: Session, kind: str) -> None:
    number = _proposal(db)
    _notice(db, number, kind)
    assert db.execute(text("SELECT at IS NOT NULL FROM approval_notice WHERE proposal_id = :p"),
                      {"p": number}).scalar_one()


def test_different_kinds_for_one_proposal_are_fine(db: Session) -> None:
    number = _proposal(db)
    for kind in ("card", "reminder", "escalation"):
        _notice(db, number, kind)
    assert db.execute(text("SELECT count(*) FROM approval_notice")).scalar_one() == 3


def test_a_second_notice_of_the_same_kind_is_refused(db: Session) -> None:
    number = _proposal(db)
    _notice(db, number, "card")
    with pytest.raises(IntegrityError), db.begin_nested():
        _notice(db, number, "card", ts="1700000001.000200")


@pytest.mark.parametrize("over", [
    {"kind": "announcement"},                 # five kinds only
    {"channel": "general"},                   # an ID, not a name
    {"channel": "C0" + "X" * 30},
    {"ts": "yesterday"},                      # a Slack message time and nothing else
    {"ts": "1700000000"},
    {"ts": "1700000000.0001; drop table proposal"},
])
def test_the_database_refuses_what_slack_would_never_send(db: Session,
                                                          over: dict[str, str]) -> None:
    number = _proposal(db)
    with pytest.raises(IntegrityError), db.begin_nested():
        _notice(db, number, **over)


def test_a_notice_needs_a_real_proposal(db: Session) -> None:
    with pytest.raises(IntegrityError), db.begin_nested():
        _notice(db, 999_999_999)


def test_the_approver_appends_and_reads_and_cannot_change_or_remove(db: Session,
                                                                    as_role: Switch) -> None:
    number = _proposal(db)
    owner_view = as_role("thalam_approver")
    _notice(owner_view, number, "card")
    assert owner_view.execute(text("SELECT count(*) FROM approval_notice")).scalar_one() == 1
    for sql in ("UPDATE approval_notice SET channel = 'C0OTHER'", "DELETE FROM approval_notice",
                "TRUNCATE approval_notice"):
        with pytest.raises(ProgrammingError), db.begin_nested():
            db.execute(text(sql))


@pytest.mark.parametrize("role", ["thalam_agent", "thalam_executor", "thalam_reader",
                                  "thalam_loader"])
def test_nobody_else_reads_or_writes_it(db: Session, as_role: Switch, role: str) -> None:
    number = _proposal(db)
    as_role(role)
    for sql in ("SELECT count(*) FROM approval_notice",
                f"INSERT INTO approval_notice (proposal_id, kind, channel, message_ts)"
                f" VALUES ({number}, 'card', 'C0TEST', '{TS}')"):
        if role == "thalam_reader" and sql.startswith("SELECT"):
            continue  # the reader holds SELECT on every table, as K2 says
        with pytest.raises(ProgrammingError), db.begin_nested():
            db.execute(text(sql))


def test_the_agent_reads_outcomes_and_still_cannot_see_who_decided(db: Session,
                                                                   as_role: Switch) -> None:
    as_role("thalam_agent")
    assert db.execute(text("SELECT count(*) FROM outcome")).scalar_one() >= 0
    for table in ("decision", "execution"):
        with pytest.raises(ProgrammingError), db.begin_nested():
            db.execute(text(f"SELECT count(*) FROM {table}"))
    with pytest.raises(ProgrammingError), db.begin_nested():
        db.execute(text("INSERT INTO outcome (proposal_id, result) VALUES (1, 'done')"))
