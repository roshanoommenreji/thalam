"""The four notes tables (SPEC-010-R9).

Append-only by grants (test_exact_grants.py lists them). This file shows the shape, the audience and
cite rules, and what each role can do with the tables.
"""
# covers: SPEC-010-R9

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


def _notes(db: Session, release_id: int) -> int:
    return int(db.execute(text(
        "INSERT INTO release_notes (release_id, source_jira, source_prs, drafted_by, lines_total,"
        " lines_fallback, requested_by) VALUES (:r, 'live', 'seeded', 'model', 1, 0, 'tester')"
        " RETURNING id"), {"r": release_id}).scalar_one())


def _line(db: Session, notes_id: int, audience: str = "engineering", position: int = 1,
          body: str = "Fixed the thing") -> int:
    return int(db.execute(text(
        "INSERT INTO release_note_line (notes_id, audience, position, text, fallback)"
        " VALUES (:n, :a, :p, :t, false) RETURNING id"),
        {"n": notes_id, "a": audience, "p": position, "t": body}).scalar_one())


def _cite(db: Session, line_id: int, fact: str = "jira:FIN-411") -> None:
    db.execute(text("INSERT INTO release_note_cite (line_id, fact_id) VALUES (:l, :f)"),
               {"l": line_id, "f": fact})


def test_a_draft_with_a_cited_line_can_be_stored(db: Session) -> None:
    notes = _notes(db, _release(db))
    line = _line(db, notes)
    _cite(db, line)
    _cite(db, line, "pr:payments-gw#212")
    _cite(db, line, "check:198")
    _cite(db, line, "check:none")
    assert db.execute(text("SELECT count(*) FROM release_note_cite")).scalar_one() == 4


@pytest.mark.parametrize("sql", [
    "INSERT INTO release_note_line (notes_id, audience, position, text, fallback)"
    " VALUES (:n, 'press', 1, 'x', false)",
    "INSERT INTO release_note_line (notes_id, audience, position, text, fallback)"
    " VALUES (:n, 'cab', 1, '', false)",
    "INSERT INTO release_note_line (notes_id, audience, position, text, fallback)"
    " VALUES (:n, 'cab', 1, repeat('x', 401), false)",
])
def test_a_line_needs_a_known_audience_and_a_sane_length(db: Session, sql: str) -> None:
    notes = _notes(db, _release(db))
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text(sql), {"n": notes})


@pytest.mark.parametrize("fact", ["FIN-411", "jira:fin-411", "pr:Payments#1", "pr:x", "jira:",
                                  "url:http://x", "check:", "check:x1", "check:-3"])
def test_a_cite_must_be_a_fact_id(db: Session, fact: str) -> None:
    line = _line(db, _notes(db, _release(db)))
    with pytest.raises(IntegrityError), db.begin_nested():
        _cite(db, line, fact)


def test_a_fact_is_cited_once_per_line_and_a_position_is_used_once(db: Session) -> None:
    notes = _notes(db, _release(db))
    line = _line(db, notes)
    _cite(db, line)
    with pytest.raises(IntegrityError), db.begin_nested():
        _cite(db, line)
    with pytest.raises(IntegrityError), db.begin_nested():
        _line(db, notes)


def test_the_counts_cannot_disagree(db: Session) -> None:
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text(
            "INSERT INTO release_notes (release_id, source_jira, source_prs, drafted_by,"
            " lines_total, lines_fallback, requested_by)"
            " VALUES (:r, 'live', 'seeded', 'model', 1, 2, 't')"), {"r": _release(db)})


def test_a_pr_fact_has_a_ref_shape_and_a_capped_title(db: Session) -> None:
    release = _release(db)
    ok = ("INSERT INTO release_fact (release_id, kind, ref, title, status, internal)"
          " VALUES (:r, 'pr', :ref, :t, 'merged', false)")
    db.execute(text(ok), {"r": release, "ref": "payments-gw#212", "t": "Fix retries"})
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text(ok), {"r": release, "ref": "PAYMENTS#x", "t": "Fix"})
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text(ok), {"r": release, "ref": "payments-gw#1", "t": "x" * 121})


def test_the_noter_writes_drafts_and_the_agent_only_reads_them(
        db: Session, as_role: Switch) -> None:
    release = _release(db)
    as_role("thalam_noter")
    notes = _notes(db, release)
    _cite(db, _line(db, notes))
    assert db.execute(text("SELECT count(*) FROM check_run")).scalar_one() == 0
    as_role("thalam_agent")
    assert db.execute(text("SELECT count(*) FROM release_note_cite")).scalar_one() == 1
    with pytest.raises(ProgrammingError), db.begin_nested():
        _notes(db, release)
    as_role(None)


@pytest.mark.parametrize("table", ["release_notes", "release_note_line", "release_note_cite",
                                   "release_fact"])
@pytest.mark.parametrize("role", ["thalam_noter", "thalam_loader", "thalam_agent",
                                  "thalam_executor"])
def test_nobody_updates_or_deletes_a_note(db: Session, as_role: Switch, table: str,
                                          role: str) -> None:
    as_role(role)
    for sql in (f"UPDATE {table} SET id = id", f"DELETE FROM {table}"):
        with pytest.raises(ProgrammingError), db.begin_nested():
            db.execute(text(sql))
    as_role(None)


def test_the_noter_and_the_others_see_only_what_they_should(db: Session, as_role: Switch) -> None:
    as_role("thalam_noter")
    for ok in ("release_fact", "check_run", "check_result", "release_item", "calendar_window"):
        db.execute(text(f"SELECT count(*) FROM {ok}"))
    for bad in ("proposal", "decision", "audit_event", "release_evidence"):
        with pytest.raises(ProgrammingError), db.begin_nested():
            db.execute(text(f"SELECT count(*) FROM {bad}"))
    as_role("thalam_loader")
    db.execute(text("INSERT INTO release_fact (release_id, kind, ref, title, status, internal)"
                    " SELECT id, 'pr', 'payments-gw#1', 't', 'merged', false FROM release"
                    " LIMIT 1"))
    as_role(None)
