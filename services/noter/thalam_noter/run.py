"""One draft for one release (SPEC-010-R9, R11).

Read the facts, ask the model for the lines, render the three audiences, and write one draft in a
single transaction. The outside reads (Jira, the model) happen before the write transaction opens,
so a slow model never holds a database transaction open. A second run is a second draft; nothing is
edited.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from sqlalchemy import Connection
from thalam_agent.jira import JiraSource
from thalam_agent.model import Model

from thalam_noter import audiences, draft, facts, store
from thalam_noter.facts import UnknownRelease
from thalam_noter.model import Draft, FactSet, Line

__all__ = ["Notes", "UnknownRelease", "Result", "run_notes"]


@dataclass(frozen=True)
class Notes:
    """Everything a run reads from, each one replaceable in a test."""

    begin: Callable[[], AbstractContextManager[Connection]]
    jira: JiraSource | None
    model: Model


@dataclass(frozen=True)
class Result:
    notes_id: int
    facts: FactSet
    draft: Draft
    rendered: dict[str, list[Line]]


def run_notes(notes: Notes, component: str, version: str, requested_by: str) -> Result:
    with notes.begin() as connection:
        release_id = facts.release_row(connection, component, version)
        if release_id is None:
            raise UnknownRelease(f"{component} {version}")
        found = facts.build_facts(connection, notes.jira, component, version)
        ready = store.readiness(connection, release_id)
    made = draft.draft(notes.model, found)
    rendered = {a: audiences.render(a, made, found, ready) for a in audiences.AUDIENCES}
    with notes.begin() as connection:
        notes_id = store.save(connection, release_id, found, made, rendered, requested_by)
    return Result(notes_id, found, made, rendered)
