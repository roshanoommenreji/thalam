"""K1's CHECK constraints, exercised on real Postgres with rows they accept and rows they refuse.

`test_migrations.py` compares the CHECKs as text (migration against models). It never inserts a
row, so a CHECK that is wrong in both places would pass. These tests insert rows as the owner,
inside the `db` fixture's rolled-back transaction, each refused row inside its own SAVEPOINT, and
name the constraint that refused it. Characterisation: they pin what the live schema does today.

Each refused row is built to break exactly one constraint. The one exception is an unknown `kind`,
which cannot satisfy `shape` either; Postgres tests CHECKs in name order, so `kind` is the one
reported, and the test accepts either name. (Name order is also why an unknown state is refused
without a window: with one, `shape` would be reported first.)

Skips without a migrated Postgres; CI sets THALAM_REQUIRE_DB=1, which makes a skip a failure.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from itertools import count

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from thalam_shared.lifecycle import STATES

CHECK_VIOLATION = "23514"
DAY = date(2026, 12, 1)
LATER = date(2026, 12, 3)
EARLIER = date(2026, 11, 30)


def _constraint_refusing(db: Session, sql: str, **params: object) -> str:
    """The name of the CHECK that refuses this statement; fails if nothing refuses it."""
    with pytest.raises(IntegrityError) as caught, db.begin_nested():
        db.execute(text(sql), params)
    orig = caught.value.orig
    assert isinstance(orig, psycopg.Error)
    assert orig.sqlstate == CHECK_VIOLATION, orig.sqlstate
    name = orig.diag.constraint_name
    assert name is not None
    return name


def _component(db: Session, name: str = "api") -> int:
    return int(db.execute(
        text("INSERT INTO component (name, owner, type, lifecycle, description) "
             "VALUES (:name, 'team-a', 'service', 'production', '') RETURNING id"),
        {"name": name},
    ).scalar_one())


def _release(db: Session, version: str = "1.0.0", component_id: int | None = None) -> int:
    component_id = _component(db) if component_id is None else component_id
    return int(db.execute(
        text("INSERT INTO release (component_id, version) VALUES (:c, :v) RETURNING id"),
        {"c": component_id, "v": version},
    ).scalar_one())


class _Events:
    """Inserts release_event rows with a fresh `at` each time (unique per release)."""

    _INSERT = ("INSERT INTO release_event (release_id, kind, state, window_start, window_end, at)"
               " VALUES (:release, :kind, :state, :start, :end, :at)")

    def __init__(self, db: Session) -> None:
        self.db = db
        self.release = _release(db)
        self._hours = count()

    def _params(self, kind: str, state: str | None, start: date | None,
                end: date | None) -> dict[str, object]:
        at = datetime(2026, 11, 1, tzinfo=UTC) + timedelta(hours=next(self._hours))
        return {"release": self.release, "kind": kind, "state": state, "start": start,
                "end": end, "at": at}

    def add(self, kind: str, state: str | None, start: date | None = None,
            end: date | None = None) -> None:
        self.db.execute(text(self._INSERT), self._params(kind, state, start, end))

    def refused_by(self, kind: str, state: str | None, start: date | None = None,
                   end: date | None = None) -> str:
        return _constraint_refusing(self.db, self._INSERT, **self._params(kind, state, start, end))


def _rows(db: Session, release_id: int) -> int:
    return int(db.execute(text("SELECT count(*) FROM release_event WHERE release_id = :r"),
                          {"r": release_id}).scalar_one())


# ---- release_event: kind, state, shape, window ----------------------------------------------


def test_release_event_shape_check_accepts_the_four_legal_rows(db: Session) -> None:
    events = _Events(db)
    events.add("state", "planned", DAY, LATER)  # a planned event carries its window
    events.add("state", "planned", DAY, DAY)  # a one-day window ends the day it starts
    events.add("state", "scoped")  # any later state carries none
    events.add("replan", None, EARLIER, DAY)  # a replan has no state and moves the window
    assert _rows(db, events.release) == 4


def test_release_event_accepts_each_of_the_nine_states_in_its_proper_shape(db: Session) -> None:
    events = _Events(db)
    for state in STATES:
        if state == "planned":
            events.add("state", state, DAY, LATER)
        else:
            events.add("state", state)
    assert _rows(db, events.release) == 9


def test_release_event_shape_check_refuses_a_planned_event_without_a_window(db: Session) -> None:
    assert _Events(db).refused_by("state", "planned") == "ck_release_event_shape"


def test_release_event_shape_check_refuses_a_window_on_any_other_state(db: Session) -> None:
    events = _Events(db)
    for state in STATES:
        if state != "planned":
            assert events.refused_by("state", state, DAY, LATER) == "ck_release_event_shape", state


def test_release_event_shape_check_refuses_a_replan_that_carries_a_state(db: Session) -> None:
    assert _Events(db).refused_by("replan", "scoped", DAY, LATER) == "ck_release_event_shape"


def test_release_event_shape_check_refuses_a_replan_without_a_window(db: Session) -> None:
    assert _Events(db).refused_by("replan", None) == "ck_release_event_shape"


def test_release_event_shape_check_refuses_a_state_event_without_a_state(db: Session) -> None:
    events = _Events(db)
    assert events.refused_by("state", None) == "ck_release_event_shape"
    assert events.refused_by("state", None, DAY, LATER) == "ck_release_event_shape"


def test_release_event_window_check_refuses_a_window_that_ends_early(db: Session) -> None:
    events = _Events(db)
    assert events.refused_by("state", "planned", LATER, DAY) == "ck_release_event_window"
    assert events.refused_by("replan", None, LATER, DAY) == "ck_release_event_window"


def test_release_event_window_check_refuses_half_a_window(db: Session) -> None:
    events = _Events(db)
    assert events.refused_by("state", "planned", DAY, None) == "ck_release_event_window"
    assert events.refused_by("state", "scoped", None, LATER) == "ck_release_event_window"


def test_release_event_state_check_refuses_an_unknown_state(db: Session) -> None:
    events = _Events(db)
    assert events.refused_by("state", "bogus") == "ck_release_event_state"
    assert events.refused_by("state", "Planned") == "ck_release_event_state"  # case counts


def test_release_event_kind_check_refuses_an_unknown_kind(db: Session) -> None:
    # Such a row also breaks `shape`; the CHECKs are tested in name order, `kind` first.
    name = _Events(db).refused_by("other", None, DAY, LATER)
    assert name in {"ck_release_event_kind", "ck_release_event_shape"}


def test_a_refused_release_event_leaves_the_transaction_usable(db: Session) -> None:
    """A refused row rolls back to its savepoint and leaves the transaction usable."""
    events = _Events(db)
    assert events.refused_by("state", "planned") == "ck_release_event_shape"
    events.add("state", "planned", DAY, LATER)
    assert _rows(db, events.release) == 1


# ---- release.version ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["1.0.0", "0.0.0", "10.20.300", "007.1.2"])
def test_release_version_check_accepts_three_numeric_parts(db: Session, version: str) -> None:
    release_id = _release(db, version)
    stored = db.execute(text("SELECT version FROM release WHERE id = :i"), {"i": release_id})
    assert stored.scalar_one() == version


@pytest.mark.parametrize("version", [
    "1.0", "1", "1.0.0.0", "v1.0.0", "1.0.0-rc1", "1.0.0+build", "1.x.0", "a.b.c", "1..0",
    "1.0.", ".1.0", "", " 1.0.0", "1.0.0 ", "-1.0.0", "1.0.0,",
])
def test_release_version_check_refuses_anything_but_three_numeric_parts(
        db: Session, version: str) -> None:
    component_id = _component(db)
    sql = "INSERT INTO release (component_id, version) VALUES (:c, :v)"
    assert _constraint_refusing(db, sql, c=component_id, v=version) == "ck_release_version"


def test_release_version_check_refuses_a_two_part_version_on_update_too(db: Session) -> None:
    release_id = _release(db)
    sql = "UPDATE release SET version = :v WHERE id = :i"
    assert _constraint_refusing(db, sql, v="2.0", i=release_id) == "ck_release_version"


# ---- the other mirror CHECKs, same pattern -------------------------------------------------------


def test_dependency_check_refuses_a_component_depending_on_itself(db: Session) -> None:
    a, b = _component(db, "a"), _component(db, "b")
    db.execute(text("INSERT INTO dependency (src_id, dst_id) VALUES (:s, :d)"), {"s": a, "d": b})
    sql = "INSERT INTO dependency (src_id, dst_id) VALUES (:s, :d)"
    assert _constraint_refusing(db, sql, s=a, d=a) == "ck_dependency_not_self"


def test_calendar_window_checks_refuse_an_unknown_kind_and_a_backwards_window(db: Session) -> None:
    insert = "INSERT INTO calendar_window (name, kind, starts, ends) VALUES (:n, :k, :s, :e)"
    db.execute(text(insert), {"n": "freeze", "k": "freeze", "s": DAY, "e": LATER})
    db.execute(text(insert), {"n": "blackout", "k": "blackout", "s": DAY, "e": DAY})
    assert _constraint_refusing(
        db, insert, n="holiday", k="holiday", s=DAY, e=LATER) == "ck_calendar_window_kind"
    assert _constraint_refusing(
        db, insert, n="backwards", k="freeze", s=LATER, e=DAY) == "ck_calendar_window_order"
