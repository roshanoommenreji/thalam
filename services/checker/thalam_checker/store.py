"""The checker's database: what it reads about a release and the two tables it writes (SPEC-009-R2).

Runs as `thalam_checker`, which can SELECT the graph tables and the evidence and INSERT `check_run`
and `check_result`, and nothing else. A Jira summary is stored in `release_item.summary` but never
selected here: only the key is read (CLAUDE.md rule 4).
"""

from __future__ import annotations

from contextlib import AbstractContextManager

from sqlalchemy import Connection, text
from thalam_shared.db import engine

from thalam_checker.model import Result


def begin_checker() -> AbstractContextManager[Connection]:
    return engine("checker").begin()


def release_row(connection: Connection, component: str, version: str) -> int | None:
    found = connection.execute(text(
        "SELECT r.id FROM release r JOIN component c ON c.id = r.component_id"
        " WHERE c.name = :c AND r.version = :v"),
        {"c": component, "v": version}).scalar_one_or_none()
    return None if found is None else int(found)


def release_keys(connection: Connection, release_id: int) -> list[str]:
    rows = connection.execute(text(
        "SELECT jira_key FROM release_item WHERE release_id = :r ORDER BY jira_key"),
        {"r": release_id})
    return [key for (key,) in rows]


def write_run(connection: Connection, release_id: int, verdict: str, source: str,
              requested_by: str) -> int:
    return int(connection.execute(text(
        "INSERT INTO check_run (release_id, verdict, source, requested_by)"
        " VALUES (:r, :v, :s, :u) RETURNING id"),
        {"r": release_id, "v": verdict, "s": source, "u": requested_by}).scalar_one())


def write_results(connection: Connection, run_id: int, results: list[Result]) -> None:
    connection.execute(text(
        "INSERT INTO check_result (check_run_id, name, severity, result, reason, evidence)"
        " VALUES (:c, :n, :s, :r, :w, :e)"),
        [{"c": run_id, "n": r.name, "s": r.severity, "r": r.result, "w": r.reason,
          "e": r.evidence} for r in results])
