"""The agent reads the latest stored notes draft, and never makes one (SPEC-010-R10, R14).

`make notes` writes `release_notes`, `release_note_line` and `release_note_cite` under its own
database role. The agent's role may SELECT them and nothing more, so a chat cannot start a draft,
edit a line or make an old one look fresh. A stored line went through the grounding check or is a
template, but it still carries words people wrote in Jira, so it is printed with its cites and goes
to the model only inside the labelled data block (rule 4). The header is fixed words and numbers.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError
from thalam_shared.db import engine

AUDIENCES = ("engineering", "customer", "cab")


class NotesUnavailable(Exception):
    """The stored drafts could not be read."""


@dataclass(frozen=True)
class StoredLine:
    text: str
    cites: tuple[str, ...]
    fallback: bool


@dataclass(frozen=True)
class LatestNotes:
    notes_id: int
    minutes: int  # how old, by the database's clock
    stale: bool  # older than NOTES_MAX_AGE_MINUTES
    drafted_by: str  # model | template
    source_jira: str  # live | stored | none
    source_prs: str  # seeded | none
    lines_total: int
    lines_fallback: int
    lines: dict[str, tuple[StoredLine, ...]]  # by audience


class NotesSource(Protocol):
    @property
    def max_age_minutes(self) -> int: ...

    def latest(self, component: str, version: str) -> LatestNotes | None: ...


def _agent_connection() -> AbstractContextManager[Connection]:
    return engine("agent").connect()


class PostgresNotes:
    def __init__(self, max_age_minutes: int,
                 connect: Callable[[], AbstractContextManager[Connection]] = _agent_connection,
                 ) -> None:
        self._max = max_age_minutes
        self._connect = connect

    @property
    def max_age_minutes(self) -> int:
        return self._max

    def latest(self, component: str, version: str) -> LatestNotes | None:
        try:
            with self._connect() as connection:
                head = connection.execute(text(
                    "SELECT n.id, n.drafted_by, n.source_jira, n.source_prs, n.lines_total,"
                    " n.lines_fallback, (extract(epoch FROM now() - n.at) / 60)::int AS minutes,"
                    " (now() - n.at > make_interval(mins => :max)) AS stale"
                    " FROM release_notes n JOIN release r ON r.id = n.release_id"
                    " JOIN component k ON k.id = r.component_id"
                    " WHERE k.name = :c AND r.version = :v ORDER BY n.at DESC, n.id DESC LIMIT 1"),
                    {"c": component, "v": version, "max": self._max}).first()
                if head is None:
                    return None
                rows = connection.execute(text(
                    "SELECT l.audience, l.text, l.fallback,"
                    " array_agg(c.fact_id ORDER BY c.fact_id) AS cites"
                    " FROM release_note_line l JOIN release_note_cite c ON c.line_id = l.id"
                    " WHERE l.notes_id = :i GROUP BY l.id ORDER BY l.audience, l.position"),
                    {"i": head.id}).all()
        except SQLAlchemyError:  # not chained: its text can hold the address and a statement
            raise NotesUnavailable from None
        by: dict[str, list[StoredLine]] = {a: [] for a in AUDIENCES}
        for row in rows:
            by.setdefault(row.audience, []).append(
                StoredLine(row.text, tuple(row.cites), row.fallback))
        return LatestNotes(head.id, head.minutes, head.stale, head.drafted_by, head.source_jira,
                           head.source_prs, head.lines_total, head.lines_fallback,
                           {a: tuple(v) for a, v in by.items()})


def header(label: str, audience: str, latest: LatestNotes, max_age_minutes: int) -> tuple[str, ...]:
    """The fixed-word lines above the quoted draft: which draft, how old, what wrote it."""
    out = [f"{audience} notes of {label}: draft {latest.notes_id}, {latest.minutes} min old"]
    if latest.stale:
        out.append(f"this draft is older than {max_age_minutes} minutes: run `make notes` again")
    out.append(f"drafted by {latest.drafted_by}; jira {latest.source_jira}; "
               f"pull requests {latest.source_prs}; {latest.lines_fallback} of "
               f"{latest.lines_total} lines fell back to a template")
    if latest.source_prs == "seeded":
        out.append("pull requests are seeded, not from a real Git host")
    return tuple(out)
