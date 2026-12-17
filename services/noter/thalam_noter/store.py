"""The noter's database: what it reads about a release and the three tables it writes (SPEC-010-R9).

Runs as `thalam_noter`, which can SELECT the graph, the pull-request facts and the readiness runs
and INSERT the three notes tables, and nothing else. A draft and its lines are written in one
transaction, so a failure part-way leaves nothing behind.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager

from sqlalchemy import Connection, text
from thalam_shared.db import engine

from thalam_noter.model import Draft, FactSet, Line, Readiness


def begin_noter() -> AbstractContextManager[Connection]:
    return engine("noter").begin()


def readiness(connection: Connection, release_id: int) -> Readiness | None:
    """The latest stored run in fixed words and pointers. `None` when no run exists."""
    run = connection.execute(text(
        "SELECT id, verdict, (EXTRACT(EPOCH FROM now() - at) / 60)::int AS age FROM check_run"
        " WHERE release_id = :r ORDER BY at DESC, id DESC LIMIT 1"), {"r": release_id}).first()
    if run is None:
        return None
    rows = connection.execute(text(
        "SELECT name, severity, result, evidence FROM check_result WHERE check_run_id = :c"
        " ORDER BY name"), {"c": run.id}).all()
    change = next((r.evidence for r in rows if r.name == "change_approved"
                   and r.evidence.startswith("CHG")), "")
    failed = tuple(r.name for r in rows if r.severity == "blocking" and r.result != "pass")
    return Readiness(int(run.id), run.verdict, max(int(run.age), 0), change, failed)


def save(connection: Connection, release_id: int, facts: FactSet, draft: Draft,
         rendered: Mapping[str, Sequence[Line]], requested_by: str) -> int:
    """One `release_notes` row, its lines for every audience and their cites. Returns its id."""
    total = sum(len(lines) for lines in rendered.values())
    fallback = sum(1 for lines in rendered.values() for line in lines if line.fallback)
    notes_id = int(connection.execute(text(
        "INSERT INTO release_notes (release_id, source_jira, source_prs, drafted_by, lines_total,"
        " lines_fallback, requested_by) VALUES (:r, :j, :p, :d, :t, :f, :u) RETURNING id"),
        {"r": release_id, "j": facts.jira, "p": facts.prs, "d": draft.drafted_by, "t": total,
         "f": fallback, "u": requested_by}).scalar_one())
    for audience, lines in rendered.items():
        for position, line in enumerate(lines, start=1):
            line_id = int(connection.execute(text(
                "INSERT INTO release_note_line (notes_id, audience, position, text, fallback)"
                " VALUES (:n, :a, :p, :t, :f) RETURNING id"),
                {"n": notes_id, "a": audience, "p": position, "t": line.text,
                 "f": line.fallback}).scalar_one())
            connection.execute(text(
                "INSERT INTO release_note_cite (line_id, fact_id) VALUES (:l, :f)"),
                [{"l": line_id, "f": cite} for cite in line.cites])
    return notes_id
