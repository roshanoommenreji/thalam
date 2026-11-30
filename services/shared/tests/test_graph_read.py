"""Postgres gives back the graph the files describe, read as thalam_reader (SPEC-002-R8)."""
# covers: SPEC-002-R8

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import DBAPIError, OperationalError, ProgrammingError
from sqlalchemy.orm import Session
from thalam_collector.company import Company, read_company, to_graph
from thalam_collector.load import load
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting
from thalam_shared.graph import make_graph
from thalam_shared.graph_read import load_graph

Switch = Callable[[str | None], Session]
COMPANY = Path(__file__).resolve().parents[3] / "evals" / "company"
NOW = datetime(2026, 11, 23, tzinfo=UTC)
INSUFFICIENT_PRIVILEGE = "42501"
READ_ONLY_TRANSACTION = "25006"


def _loaded(as_role: Switch) -> Company:
    """The fixture company, loaded the real way: thalam_collector.load, as thalam_loader."""
    company = read_company(COMPANY)
    load(as_role("thalam_loader"), company, now=NOW)
    return company


def _sqlstate(session: Session, sql: str) -> str | None:
    """The SQLSTATE that refused `sql`, or None if it ran. The statement is undone either way."""
    try:
        with session.begin_nested() as savepoint:
            session.execute(text(sql))
            savepoint.rollback()
    except ProgrammingError as exc:
        return getattr(exc.orig, "sqlstate", None)
    return None


def test_the_database_read_matches_the_files(as_role: Switch) -> None:
    company = _loaded(as_role)
    got = load_graph(as_role("thalam_reader"))
    assert got == to_graph(company)
    # Equal to an empty graph would also pass if both sides came back empty.
    assert (len(got.components), len(got.releases), len(got.windows)) == (8, 17, 2)
    assert sum(len(r.needs) for r in got.releases) == 9
    assert sum(len(dsts) for dsts in got.depends_on.values()) == 11


def test_an_empty_database_reads_as_an_empty_graph(as_role: Switch) -> None:
    assert load_graph(as_role("thalam_reader")) == make_graph([], [], [])


def test_a_write_through_the_reader_is_refused(as_role: Switch) -> None:
    """K2: the reader holds SELECT and nothing else, on a mirror and on a written-once table."""
    company = _loaded(as_role)
    reader = as_role("thalam_reader")
    assert reader.execute(text("SELECT current_user")).scalar() == "thalam_reader"
    assert load_graph(reader) == to_graph(company)  # it can read
    for table, column in (("component", "name"), ("release_event", "kind")):
        for sql in (f"INSERT INTO {table} DEFAULT VALUES",
                    f"UPDATE {table} SET {column} = {column}",
                    f"DELETE FROM {table}"):
            assert _sqlstate(reader, sql) == INSUFFICIENT_PRIVILEGE, sql
    assert load_graph(reader) == to_graph(company)  # and nothing changed


def test_the_real_reader_login_reads_in_one_snapshot(migrated_engine: Engine) -> None:
    """A real login, opened as `make ask` will open it: the role's own settings apply, which SET
    ROLE skips. Not the `db` fixture: its TRUNCATE locks would block a second connection."""
    reader = engine("reader").execution_options(isolation_level="REPEATABLE READ")
    try:
        with Session(reader) as session:
            load_graph(session)
            assert session.execute(text("SELECT current_user")).scalar() == "thalam_reader"
            # Still inside the one transaction load_graph read in: it did not commit or close it.
            assert session.in_transaction()
            isolation = session.execute(text("SHOW transaction_isolation")).scalar()
            assert isolation == "repeatable read"
            with pytest.raises(DBAPIError) as refused:
                session.execute(text("INSERT INTO component DEFAULT VALUES"))
            # default_transaction_read_only = on refuses it first; the missing grant would next.
            state = getattr(refused.value.orig, "sqlstate", None)
            assert state in (READ_ONLY_TRANSACTION, INSUFFICIENT_PRIVILEGE)
    except MissingSetting as exc:
        pytest.fail(f"set {exc.args[0]} in .env (see .env.example)")
    except OperationalError:
        pytest.fail("cannot log in as thalam_reader: run `make db-roles` (passwords in .env)")


def test_a_component_that_left_the_catalog_reads_as_retired(as_role: Switch) -> None:
    company = _loaded(as_role)
    as_role("thalam_loader").execute(
        text("UPDATE component SET retired_at = :at WHERE name = 'catalog-svc'"), {"at": NOW})
    expected = to_graph(company)
    retired = replace(expected.components["catalog-svc"], retired=True)
    got = load_graph(as_role("thalam_reader"))
    assert got == replace(expected, components={**expected.components, "catalog-svc": retired})
    assert [name for name, c in got.components.items() if c.retired] == ["catalog-svc"]


def test_it_reads_no_free_text(as_role: Switch) -> None:
    """A description and a summary are untrusted (CLAUDE.md rule 4) and a Graph has nowhere to
    hold them, so no statement may fetch them."""
    _loaded(as_role)
    reader = as_role("thalam_reader")
    statements: list[str] = []

    def record(*args: Any) -> None:
        statements.append(args[2])  # (conn, cursor, statement, parameters, context, many)

    connection = reader.connection()
    event.listen(connection, "before_cursor_execute", record)
    try:
        load_graph(reader)
    finally:
        event.remove(connection, "before_cursor_execute", record)
    assert statements
    sql = " ".join(statements).lower()
    for free_text in ("description", "summary", "release_item"):
        assert free_text not in sql


def test_a_snapshot_the_graph_refuses_is_refused_not_repaired(as_role: Switch) -> None:
    """Every Graph goes through make_graph, so a need whose range does not parse is an error."""
    _loaded(as_role)
    as_role(None).execute(text("UPDATE release_need SET spec = 'banana' WHERE id = "
                               "(SELECT min(id) FROM release_need)"))
    with pytest.raises(ValueError, match="not a version range"):
        load_graph(as_role("thalam_reader"))
