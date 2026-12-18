"""A load writes nothing on any problem, adds only what is new, never changes history
(SPEC-002-R6, R7). The database tests run as thalam_loader, so the grants (K2) are proved enough:
a loader that tried to UPDATE or DELETE a written-once row would fail with "permission denied"."""
# covers: SPEC-002-R4, SPEC-002-R6, SPEC-002-R7

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

import pytest
from sqlalchemy import Engine, event, func, select, text
from sqlalchemy.orm import Session
from thalam_collector import __main__ as cli
from thalam_collector import load as load_module
from thalam_collector.company import read_company
from thalam_collector.load import TABLES, load
from thalam_collector.problems import LoadError
from thalam_shared import models
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting

Make = Callable[..., Path]
Switch = Callable[[str | None], Session]
NOW = datetime(2026, 11, 23, tzinfo=UTC)
CASES = [  # (file, old, new, expected file, expected text in the problem)
    ("catalog/team.yaml", "metadata: {name: db-svc}", "metadata: {name: [", "catalog/team.yaml",
     "not valid YAML"),
    ("releases/api.yaml", "component: api\n", "component: api\ncolour: blue\n",
     "releases/api.yaml", "colour"),
    ("catalog/team.yaml", "owner: team-a", "owner: group:nobody", "catalog/team.yaml",
     "spec.owner"),
    ("catalog/team.yaml", "component:db-svc", "component:nothing", "catalog/team.yaml",
     "spec.dependsOn[0]"),
    ("releases/api.yaml", "{db-svc:", "{ghost:", "releases/api.yaml", "needs.ghost"),
    ("releases/api.yaml", "{db-svc:", "{api:", "releases/api.yaml", "its own component"),
    ("releases/db-svc.yaml", "releases:\n", "releases:\n  - version: 2.0.0\n"
     "    window: [2026-11-20, 2026-11-20]\n    events:\n"
     "      - planned 2026-11-01T10:00:00+05:30\n",
     "releases/db-svc.yaml", "defined twice"),
    ("releases/api.yaml", "version: 1.1.0", "version: 1.1", "releases/api.yaml", "is not X.Y.Z"),
    ("releases/api.yaml", '">=2.0.0"', '"~=2.0"', "releases/api.yaml", "not a version range"),
    ("calendar.yaml", "starts: 2026-12-19", "starts: 2027-02-01", "calendar.yaml",
     "ends before it starts"),
    ("releases/db-svc.yaml", "scoped 2026-11-02", "released 2026-11-02", "releases/db-svc.yaml",
     "planned cannot move to released"),
    ("releases/db-svc.yaml", "scoped 2026-11-02", "scoped 2026-10-02", "releases/db-svc.yaml",
     "is not later than"),
    ("jira/versions.json", '"name": "db-svc 2.0.0"', '"name": "db-svc 9.9.9"',
     "jira/versions.json", "names no release"),
]
DB_SVC = "releases/db-svc.yaml"
API = "releases/api.yaml"
NO_ISSUES = '{"issues": []}\n'
TWO_WINDOWS = (
    "windows:\n"
    "  - {name: year-end freeze, kind: freeze, starts: 2026-12-19, ends: 2027-01-04}\n"
    "  - {name: spring, kind: blackout, starts: 2027-03-01, ends: 2027-03-02}\n")
OLD = """\
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: old-svc}
spec: {type: service, lifecycle: deprecated, owner: team-a, dependsOn: ["component:db-svc"]}
"""
SECRET = "not-a-real-password"  # a password the CLI must never print


def _counts(db: Session) -> dict[str, int]:
    return {name: db.scalar(select(func.count()).select_from(model)) or 0
            for name, model in TABLES.items()}


def _history(db: Session) -> list[tuple[object, ...]]:
    """Every written-once row, in full, so a test can tell that none of them changed."""
    return [
        *sorted((r.id, r.component_id, r.version, r.jira_version_id, r.created_at)
                for r in db.scalars(select(models.Release))),
        *sorted((n.id, n.release_id, n.component_id, n.spec)
                for n in db.scalars(select(models.ReleaseNeed))),
        *sorted((e.id, e.release_id, e.kind, e.state, e.window_start, e.window_end, e.at)
                for e in db.scalars(select(models.ReleaseEvent))),
    ]


def _snapshot(db: Session) -> dict[str, list[tuple[Any, ...]]]:
    """Every column of every row of the seven tables, read with Core."""
    return {name: sorted((tuple(row) for row in db.execute(select(model.__table__))), key=repr)
            for name, model in TABLES.items()}


@contextmanager
def _statements(db: Session) -> Iterator[list[str]]:
    seen: list[str] = []

    def before(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any,
               executemany: bool) -> None:
        seen.append(statement)

    target = db.get_bind()
    event.listen(target, "before_cursor_execute", before)
    try:
        yield seen
    finally:
        event.remove(target, "before_cursor_execute", before)


def _writes(statements: list[str]) -> list[str]:
    return [s for s in statements if s.split(None, 1)[0].upper() in {"INSERT", "UPDATE", "DELETE"}]


@pytest.mark.parametrize(("file", "old", "new", "where", "text"), CASES)
def test_a_bad_file_fails_the_load_and_names_itself(company_tree: Make, file: str, old: str,
                                                     new: str, where: str, text: str) -> None:
    with pytest.raises(LoadError) as caught:
        read_company(company_tree(replace={file: (old, new)}))
    assert any(p.file == where and text in str(p) for p in caught.value.problems), [
        str(p) for p in caught.value.problems]


def test_loading_twice_adds_nothing(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    company = read_company(company_tree())
    first = load(db, company, now=NOW)
    assert first.added == {"component": 2, "dependency": 1, "release": 3, "release_need": 1,
                           "release_event": 10, "release_item": 1, "calendar_window": 1}
    db.expunge_all()  # the second load must read the database, not the first load's objects
    before = _snapshot(db)
    with _statements(db) as seen:
        second = load(db, company, now=NOW)
    assert (second.added, second.updated, second.removed) == ({}, {}, {})
    assert (second.retired, second.revived) == ((), ())
    assert _writes(seen) == []  # not one INSERT, UPDATE or DELETE
    db.expunge_all()
    assert _snapshot(db) == before


# covers: SPEC-011-R2
def test_an_event_written_at_runtime_does_not_stop_the_next_load(as_role: Switch,
                                                                 company_tree: Make) -> None:
    db = as_role("thalam_loader")
    company = read_company(company_tree())
    load(db, company, now=NOW)
    db.execute(text(
        "INSERT INTO release_event (release_id, kind, state, at, source)"
        " SELECT id, 'state', 'deploying', clock_timestamp(), 'runtime' FROM release"))
    db.expunge_all()
    again = load(db, company, now=NOW)
    assert (again.added, again.updated, again.removed) == ({}, {}, {})


def test_new_events_are_appended_and_old_rows_never_change(as_role: Switch,
                                                           company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    old = sorted((e.id, e.kind, e.state, e.at) for e in db.scalars(select(models.ReleaseEvent)))
    later = company_tree(replace={"releases/db-svc.yaml": (
        "      - scoped 2026-11-02T10:00:00+05:30\n",
        "      - scoped 2026-11-02T10:00:00+05:30\n      - ready 2026-11-05T10:00:00+05:30\n")})
    assert load(db, read_company(later), now=NOW).added == {"release_event": 1}
    now_rows = sorted((e.id, e.kind, e.state, e.at)
                      for e in db.scalars(select(models.ReleaseEvent)))
    assert now_rows[: len(old)] == old and len(now_rows) == len(old) + 1


def test_an_appended_replan_still_loads(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    later = company_tree(replace={DB_SVC: (
        "      - scoped 2026-11-02T10:00:00+05:30\n",
        "      - scoped 2026-11-02T10:00:00+05:30\n"
        "      - replan 2026-11-05T10:00:00+05:30 2026-11-28 2026-11-28\n")})
    assert load(db, read_company(later), now=NOW).added == {"release_event": 1}


def test_a_replan_is_a_new_event_not_a_changed_row(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _history(db)
    replanned = company_tree(replace={"releases/db-svc.yaml": (
        "      - scoped 2026-11-02T10:00:00+05:30\n",
        "      - scoped 2026-11-02T10:00:00+05:30\n"
        "      - replan 2026-11-03T10:00:00+05:30 2026-11-25 2026-11-26\n")})
    assert load(db, read_company(replanned), now=NOW).added == {"release_event": 1}
    after = _history(db)
    assert all(row in after for row in before) and len(after) == len(before) + 1


def test_a_rewritten_history_fails_and_writes_nothing(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _snapshot(db)
    rewritten = company_tree(replace={
        "releases/db-svc.yaml": ("      - scoped 2026-11-02T10:00:00+05:30\n", ""),
        "catalog/team.yaml": ("description: The API.", "description: Changed."),
    })
    with pytest.raises(LoadError) as caught:
        load(db, read_company(rewritten), now=NOW)
    problem = caught.value.problems[0]
    assert "missing from the files" in str(problem)
    assert problem.file == "releases/db-svc.yaml" and problem.field == "db-svc 2.0.0"
    assert _snapshot(db) == before
    api = db.scalars(select(models.Component).where(models.Component.name == "api")).one()
    assert api.description == "The API."


def test_a_back_dated_event_is_refused(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _snapshot(db)
    back = company_tree(replace={DB_SVC: (
        "      - scoped 2026-11-02T10:00:00+05:30\n",
        "      - replan 2026-11-01T12:00:00+05:30 2026-11-25 2026-11-25\n"
        "      - scoped 2026-11-02T10:00:00+05:30\n")})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(back), now=NOW)
    (problem,) = caught.value.problems
    assert problem.file == DB_SVC
    assert "a new event is dated before the release's latest stored event" in problem.message
    assert "'2026-11-02T04:30:00+00:00'" in problem.message  # the latest stored event
    assert "replan at 2026-11-01T06:30:00+00:00" in problem.message  # the offender, by name
    assert "history is only appended" in problem.message
    assert _snapshot(db) == before


def test_a_changed_planned_window_says_to_replan(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _snapshot(db)
    moved = company_tree(replace={DB_SVC: ("window: [2026-11-20, 2026-11-20]",
                                           "window: [2026-11-21, 2026-11-21]")})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(moved), now=NOW)
    assert [(p.file, p.message) for p in caught.value.problems] == [
        (DB_SVC, "a planned release's window can only move with a replan event")]
    assert _snapshot(db) == before


def test_missing_events_are_named_three_at_a_time(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    cut = company_tree(replace={API: (
        "      - scoped 2026-09-02T10:00:00+05:30\n"
        "      - ready 2026-09-03T10:00:00+05:30\n"
        "      - change_approved 2026-09-04T10:00:00+05:30\n"
        "      - deploying 2026-10-01T09:00:00+05:30\n"
        "      - verifying 2026-10-01T09:30:00+05:30\n"
        "      - released 2026-10-01T11:00:00+05:30\n", "")})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(cut), now=NOW)
    (problem,) = caught.value.problems
    assert "6 event(s) in the database are missing from the files" in problem.message
    assert "'scoped at 2026-09-02T04:30:00+00:00'" in problem.message
    assert "'ready at 2026-09-03T04:30:00+00:00'" in problem.message
    assert "'change_approved at 2026-09-04T04:30:00+00:00'" in problem.message
    assert "deploying at" not in problem.message
    assert "and 3 more" in problem.message
    assert "history is written once" in problem.message


def test_a_changed_need_range_is_refused(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _snapshot(db)
    changed = company_tree(replace={API: ('">=2.0.0"', '">=1.0.0"')})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(changed), now=NOW)
    assert [(p.file, p.message) for p in caught.value.problems] == [
        (API, "its needs differ from the ones already loaded ('db-svc'); "
              "a release's needs are written once")]
    assert _snapshot(db) == before


JIRA_ID_CHANGES = [
    pytest.param(
        {"jira/versions.json": ('{"id": "2", "name"', '{"id": "9", "name"'),
         "jira/search.json": ('[{"id": "2"', '[{"id": "9"')}, {},
        id="to-another-id"),
    pytest.param(
        {}, {"jira/versions.json": '[{"id": "1", "name": "api 1.0.0"},'
                                   ' {"id": "3", "name": "db-svc 2.0.0"}]\n',
             "jira/search.json": NO_ISSUES},
        id="to-nothing"),
]


@pytest.mark.parametrize(("replace", "files"), JIRA_ID_CHANGES)
def test_a_changed_jira_version_is_refused(as_role: Switch, company_tree: Make,
                                           replace: dict[str, tuple[str, str]],
                                           files: dict[str, str]) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _snapshot(db)
    with pytest.raises(LoadError) as caught:
        load(db, read_company(company_tree(replace=replace, files=files)), now=NOW)
    assert [(p.file, "its Jira version differs" in p.message) for p in caught.value.problems] == [
        (API, True)]
    assert _snapshot(db) == before


def test_changed_needs_or_jira_version_fail_rather_than_being_ignored(
        as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _counts(db)
    needs = company_tree(replace={"releases/api.yaml": ('">=2.0.0"', '">=2.1.0"')})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(needs), now=NOW)
    assert "needs are written once" in str(caught.value.problems[0])
    jira = company_tree(replace={"jira/versions.json": ('"id": "2"', '"id": "22"'),
                                 "jira/search.json": ('"id": "2"', '"id": "22"')})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(jira), now=NOW)
    assert "Jira version" in str(caught.value.problems[0])
    assert _counts(db) == before


def test_a_vanished_release_fails(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _snapshot(db)
    gone = company_tree(
        replace={"releases/api.yaml": ("  - version: 1.1.0\n    window: [2026-12-01, 2026-12-01]\n"
                                       '    needs: {db-svc: ">=2.0.0"}\n    events:\n'
                                       "      - planned 2026-11-10T10:00:00+05:30\n", "")},
        files={"jira/versions.json": '[{"id": "1", "name": "api 1.0.0"},'
                                     ' {"id": "3", "name": "db-svc 2.0.0"}]\n',
               "jira/search.json": '{"issues": []}\n'},
    )
    with pytest.raises(LoadError) as caught:
        load(db, read_company(gone), now=NOW)
    assert "no longer" in str(caught.value.problems[0])
    assert _snapshot(db) == before


def test_a_warning_still_loads(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    root = company_tree(replace={"catalog/team.yaml": (', dependsOn: ["component:db-svc"]', "")})
    report = load(db, read_company(root), now=NOW)
    assert report.warnings == (
        "api 1.1.0 needs db-svc, but api's catalog entry does not depend on it",)
    assert report.added["release_need"] == 1


def test_items_and_windows_follow_the_files(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    changed = company_tree(
        replace={"calendar.yaml": ("year-end freeze, kind: freeze, starts: 2026-12-19",
                                   "year-end freeze, kind: blackout, starts: 2026-12-20")},
        files={"jira/search.json": '{"issues": [{"key": "API-2", "fields": {"summary":'
                                   ' "Another   thing", "status": {"name": "Done"},'
                                   ' "fixVersions": [{"id": "2"}]}}]}\n'})
    assert load(db, read_company(changed), now=NOW).added == {"release_item": 1}
    assert [(i.jira_key, i.summary, i.status) for i in db.scalars(select(models.ReleaseItem))] == [
        ("API-2", "Another thing", "Done")]  # API-1 left the files, so it left the mirror
    window = db.scalars(select(models.CalendarWindow)).one()
    assert (window.kind, window.starts.isoformat()) == ("blackout", "2026-12-20")


@pytest.mark.parametrize("planned", ["2026-11-01T10:00:00+05:30", "2026-11-01T12:00:00+05:30"],
                         ids=["ordinary", "repeated-hour"])
def test_the_history_check_holds_in_any_time_zone(as_role: Switch, company_tree: Make,
                                                  planned: str) -> None:
    """2026-11-01T12:00+05:30 falls in the hour that repeats when New York's clocks go back. Read
    back in that zone it never compared equal to the file's own spelling of the same instant."""
    db = as_role("thalam_loader")
    root = company_tree(replace={DB_SVC: ("planned 2026-11-01T10:00:00+05:30",
                                          f"planned {planned}")})
    company = read_company(root)
    db.execute(text("SET LOCAL TIME ZONE 'America/New_York'"))
    load(db, company, now=NOW)
    db.expunge_all()
    assert load(db, company, now=NOW).added == {}


def test_a_load_takes_the_advisory_lock(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    held = db.execute(text(
        "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted"
        " AND pid = pg_backend_pid() AND objsubid = 1"
        " AND objid::bigint = (hashtext('thalam.load')::bigint & 4294967295)")).scalar()
    assert held == 1


def _second_load(engine: Engine, company: Any, outcome: dict[str, object]) -> None:
    try:
        with Session(engine) as session, session.begin():
            outcome["added"] = load(session, company, now=NOW).added
    except Exception as exc:
        outcome["error"] = type(exc).__name__


def _two_loads(engine: Engine, company: Any,
               first_load: Callable[[Session], object]) -> dict[str, object]:
    """Two real connections, real commits (the owner role: this proves the lock, not the grants).
    It wipes the seven tables afterwards, so it will not run in a database that holds a company."""
    with engine.connect() as probe:
        if probe.execute(text("SELECT count(*) FROM component")).scalar():
            pytest.skip("this database holds a company; the test would have to wipe it")
    outcome: dict[str, object] = {}
    first = Session(engine)
    waiter = threading.Thread(target=_second_load, args=(engine, company, outcome))
    try:
        first_load(first)  # its transaction stays open: nothing is committed yet
        waiter.start()
        deadline = time.monotonic() + 10
        queued = 0
        with engine.connect() as probe:
            while time.monotonic() < deadline:
                queued = int(probe.execute(text(
                    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
                )).scalar() or 0)
                if queued:
                    break
                probe.rollback()
                time.sleep(0.05)
        assert queued, "the second load never waited for the first"
        first.commit()
        waiter.join(10)
        assert not waiter.is_alive()
        return outcome
    finally:
        first.rollback()
        first.close()
        if waiter.is_alive():  # an unstarted thread cannot be joined, and that would hide the error
            waiter.join(10)
        with engine.begin() as wipe:
            names = ", ".join(name for name in TABLES)
            wipe.execute(text(f"TRUNCATE {names} CASCADE"))


def test_two_loads_at_once_queue_instead_of_colliding(migrated_engine: Engine,
                                                      company_tree: Make) -> None:
    company = read_company(company_tree())
    outcome = _two_loads(migrated_engine, company, lambda s: load(s, company, now=NOW))
    assert outcome == {"added": {}}  # it saw the first load's rows: no IntegrityError


def test_a_failing_first_load_is_not_hidden_by_the_cleanup(migrated_engine: Engine,
                                                           company_tree: Make) -> None:
    def boom(session: Session) -> None:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        _two_loads(migrated_engine, read_company(company_tree()), boom)


def test_a_case_only_rename_is_refused(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    add_old = {"catalog/team.yaml": ("owner: team-a}\n", "owner: team-a}\n" + OLD)}
    load(db, read_company(company_tree(replace=add_old)), now=NOW)
    before = _snapshot(db)
    renamed = company_tree(replace={"catalog/team.yaml": (
        "owner: team-a}\n", "owner: team-a}\n" + OLD.replace("old-svc", "Old-Svc"))})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(renamed), now=NOW)
    (problem,) = caught.value.problems
    assert problem.file == "catalog/team.yaml"
    assert problem.field.endswith(".metadata.name")
    assert problem.message == ("'Old-Svc' is already loaded as 'old-svc'; "
                               "renaming only the case is not supported")
    assert _snapshot(db) == before


def test_a_retired_name_cannot_come_back_in_another_case(as_role: Switch,
                                                         company_tree: Make) -> None:
    db = as_role("thalam_loader")
    add_old = {"catalog/team.yaml": ("owner: team-a}\n", "owner: team-a}\n" + OLD)}
    load(db, read_company(company_tree(replace=add_old)), now=NOW)
    load(db, read_company(company_tree()), now=NOW)  # old-svc leaves the catalog: retired
    back = company_tree(replace={"catalog/team.yaml": (
        "owner: team-a}\n", "owner: team-a}\n" + OLD.replace("old-svc", "OLD-SVC"))})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(back), now=NOW)
    assert "'OLD-SVC' is already loaded as 'old-svc'" in caught.value.problems[0].message


CHANGES = [  # (first company, second company, added, updated, removed)
    pytest.param(
        {}, {"replace": {"catalog/team.yaml": ("description: The API.", "description: New.")}},
        {}, {"component": 1}, {}, id="an-edited-description"),
    pytest.param(
        {}, {"replace": {"jira/search.json": ("In Progress", "Done")}},
        {}, {"release_item": 1}, {}, id="an-item-status"),
    pytest.param(
        {}, {"files": {"jira/search.json": NO_ISSUES}},
        {}, {}, {"release_item": 1}, id="a-dropped-item"),
    pytest.param(
        {}, {"replace": {"catalog/team.yaml": (', dependsOn: ["component:db-svc"]', "")}},
        {}, {}, {"dependency": 1}, id="a-dropped-edge"),
    pytest.param(
        {"files": {"calendar.yaml": TWO_WINDOWS}}, {},
        {}, {}, {"calendar_window": 1}, id="a-dropped-window"),
    pytest.param(
        {}, {"files": {"calendar.yaml": TWO_WINDOWS}},
        {"calendar_window": 1}, {}, {}, id="an-added-window"),
    pytest.param(
        {}, {"replace": {"calendar.yaml": ("ends: 2027-01-04", "ends: 2027-01-05")}},
        {}, {"calendar_window": 1}, {}, id="a-moved-window"),
]


@pytest.mark.parametrize(("first", "second", "added", "updated", "removed"), CHANGES)
def test_the_report_counts_what_a_load_changed(as_role: Switch, company_tree: Make,
                                               first: dict[str, Any], second: dict[str, Any],
                                               added: dict[str, int], updated: dict[str, int],
                                               removed: dict[str, int]) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree(**first)), now=NOW)
    report = load(db, read_company(company_tree(**second)), now=NOW)
    assert (report.added, report.updated, report.removed) == (added, updated, removed)
    assert (report.retired, report.revived) == ((), ())


def test_a_retired_component_that_returns_is_revived(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    with_old = company_tree(replace={"catalog/team.yaml": ("owner: team-a}\n",
                                                           "owner: team-a}\n" + OLD)})
    load(db, read_company(with_old), now=NOW)
    gone = load(db, read_company(company_tree()), now=NOW)
    assert (gone.retired, gone.revived, gone.removed) == (("old-svc",), (), {"dependency": 1})
    back = load(db, read_company(with_old), now=datetime(2027, 1, 1, tzinfo=UTC))
    assert (back.retired, back.revived) == ((), ("old-svc",))
    assert (back.added, back.updated, back.removed) == ({"dependency": 1}, {}, {})
    row = db.scalars(select(models.Component).where(models.Component.name == "old-svc")).one()
    assert row.retired_at is None


def test_a_load_that_fails_part_way_writes_nothing(as_role: Switch, company_tree: Make,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """load() never rolls back: the caller owns the transaction. Here the caller's savepoint does,
    after the components, edges, releases, events and items were already written."""
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    db.expunge_all()
    before = _snapshot(db)
    more = company_tree(
        replace={"catalog/team.yaml": ("owner: team-a}\n", "owner: team-a}\n" + OLD),
                 DB_SVC: ("      - scoped 2026-11-02T10:00:00+05:30\n",
                          "      - scoped 2026-11-02T10:00:00+05:30\n"
                          "      - ready 2026-11-05T10:00:00+05:30\n"),
                 "jira/search.json": ("In Progress", "Done")},
        files={"calendar.yaml": TWO_WINDOWS})

    def boom(session: Session, *args: object, **kwargs: object) -> None:
        count = session.execute(select(models.Component.id)).all()
        assert len(count) == 3, "the components were written before the failure"
        raise RuntimeError("boom")

    monkeypatch.setattr(load_module, "_windows", boom)
    with pytest.raises(RuntimeError, match="boom"), db.begin_nested():
        load(db, read_company(more), now=NOW)
    db.expunge_all()
    assert _snapshot(db) == before


def test_a_range_written_two_ways_loads_as_one(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    spaced = company_tree(replace={API: ('">=2.0.0"', '">= 2.0.0"')})
    report = load(db, read_company(spaced), now=NOW)
    assert (report.added, report.updated, report.removed) == ({}, {}, {})


def test_a_naive_now_is_refused(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    with pytest.raises(ValueError, match="timezone-aware"):
        load(db, read_company(company_tree()), now=datetime(2026, 11, 23))


OLD_MANIFEST = """\
component: old-svc
releases:
  - version: 1.0.0
    window: [2026-08-01, 2026-08-01]
    needs: {db-svc: ">=1.0.0"}
    events:
      - planned 2026-07-01T10:00:00+05:30
      - scoped 2026-07-02T10:00:00+05:30
"""
IN_FLIGHT = ""  # still scoped
CANCELLED = "      - cancelled 2026-07-03T10:00:00+05:30\n"
RELEASED = (
    "      - ready 2026-07-03T10:00:00+05:30\n"
    "      - change_approved 2026-07-04T10:00:00+05:30\n"
    "      - deploying 2026-08-01T09:00:00+05:30\n"
    "      - verifying 2026-08-01T09:30:00+05:30\n"
    "      - released 2026-08-01T11:00:00+05:30\n")
OLD_VERSIONS = ('[{"id": "1", "name": "api 1.0.0"}, {"id": "2", "name": "api 1.1.0"},'
                ' {"id": "3", "name": "db-svc 2.0.0"}, {"id": "4", "name": "old-svc 1.0.0"}]\n')
OLD_ISSUES = (
    '{"issues": [{"key": "API-1", "fields": {"summary": "Call the new db endpoint",'
    ' "status": {"name": "In Progress"}, "fixVersions": [{"id": "2"}]}},'
    ' {"key": "OLD-1", "fields": {"summary": "Old work", "status": {"name": "Done"},'
    ' "fixVersions": [{"id": "4"}]}}]}\n')
HISTORY = ("release", "release_need", "release_event")


def _with_old(company_tree: Make, tail: str, **more: Any) -> Path:
    """The minimal company plus old-svc: a component, its manifest, its Jira version and item."""
    replace = {"catalog/team.yaml": ("owner: team-a}\n", "owner: team-a}\n" + OLD)}
    replace.update(more.pop("replace", {}))
    return company_tree(replace=replace, files={
        "releases/old-svc.yaml": OLD_MANIFEST + tail, "jira/versions.json": OLD_VERSIONS,
        "jira/search.json": OLD_ISSUES, **more.pop("files", {})})


def test_a_component_leaves_the_catalog_and_keeps_its_history(as_role: Switch,
                                                              company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(_with_old(company_tree, RELEASED)), now=NOW)
    db.expunge_all()
    before = _snapshot(db)
    report = load(db, read_company(company_tree()), now=NOW)
    assert report.retired == ("old-svc",)
    # Its edge and its Jira item follow the files; nothing else is removed.
    assert (report.added, report.updated, report.removed) == (
        {}, {}, {"dependency": 1, "release_item": 1})
    db.expunge_all()
    after = _snapshot(db)
    for table in HISTORY:  # its release, its need and its seven events stay as they were
        assert after[table] == before[table]
    assert len(after["release"]) == 4 and len(after["release_event"]) == 17
    old = [row for row in after["component"] if row[1] == "old-svc"]
    assert [row[-1] for row in old] == [NOW]  # retired_at, dated by the load that noticed
    assert [row for row in after["component"] if row[1] != "old-svc"] == [
        row for row in before["component"] if row[1] != "old-svc"]
    # A second load finds nothing to do.
    with _statements(db) as seen:
        again = load(db, read_company(company_tree()), now=datetime(2027, 1, 1, tzinfo=UTC))
    assert (again.added, again.updated, again.removed, again.retired) == ({}, {}, {}, ())
    assert _writes(seen) == []
    db.expunge_all()
    assert _snapshot(db) == after


def test_a_component_with_a_release_in_flight_cannot_leave(as_role: Switch,
                                                           company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(_with_old(company_tree, IN_FLIGHT)), now=NOW)
    db.expunge_all()
    before = _snapshot(db)
    with pytest.raises(LoadError) as caught:
        load(db, read_company(company_tree()), now=NOW)
    (problem,) = caught.value.problems
    assert problem.file == "catalog/"
    assert problem.message == ("'old-svc' left the catalog but old-svc 1.0.0 is still scoped: "
                               "cancel or finish it in its manifest first, then remove the "
                               "component")
    db.expunge_all()
    assert _snapshot(db) == before
    # The way out: cancel it while the component is still in the catalog, then remove it.
    cancelled = load(db, read_company(_with_old(company_tree, CANCELLED)), now=NOW)
    assert cancelled.added == {"release_event": 1}
    assert load(db, read_company(company_tree()), now=NOW).retired == ("old-svc",)


def test_a_dependent_keeps_its_stored_need_on_a_component_that_left(as_role: Switch,
                                                                    company_tree: Make) -> None:
    db = as_role("thalam_loader")
    needs_old = {API: ('needs: {db-svc: ">=2.0.0"}',
                       'needs: {db-svc: ">=2.0.0", old-svc: ">=1.0.0"}')}
    load(db, read_company(_with_old(company_tree, RELEASED, replace=needs_old)), now=NOW)

    def needs_on_old() -> int:
        return len(db.scalars(
            select(models.ReleaseNeed.id).join(
                models.Component, models.ReleaseNeed.component_id == models.Component.id)
            .where(models.Component.name == "old-svc")).all())

    assert needs_on_old() == 1
    # The manifest can no longer name old-svc (the file reader refuses unknown names).
    report = load(db, read_company(company_tree()), now=NOW)  # no "needs differ"
    assert report.retired == ("old-svc",)
    assert needs_on_old() == 1  # the stored need row is still there


def test_a_component_that_returns_must_bring_its_history(as_role: Switch,
                                                         company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(_with_old(company_tree, RELEASED)), now=NOW)
    load(db, read_company(company_tree()), now=NOW)
    db.expunge_all()
    before = _snapshot(db)
    no_manifest = company_tree(replace={  # back in the catalog, but without its manifest
        "catalog/team.yaml": ("owner: team-a}\n", "owner: team-a}\n" + OLD)})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(no_manifest), now=NOW)
    assert [(p.file, p.message) for p in caught.value.problems] == [
        ("releases/", "the database holds this release but the files no longer do; "
                      "history is written once")]
    db.expunge_all()
    assert _snapshot(db) == before
    back = load(db, read_company(_with_old(company_tree, RELEASED)), now=NOW)
    assert back.revived == ("old-svc",) and back.retired == ()
    row = db.scalars(select(models.Component).where(models.Component.name == "old-svc")).one()
    assert row.retired_at is None


def test_a_first_load_writes_each_table_in_one_statement(as_role: Switch,
                                                         company_tree: Make) -> None:
    """NULLs differ between events (a window or not, a state or not): that must not split the rows
    of a table into one statement per run."""
    db = as_role("thalam_loader")
    company = read_company(company_tree())
    with _statements(db) as seen:
        load(db, company, now=NOW)
    inserts = [s.split()[2] for s in seen if s.split(None, 1)[0].upper() == "INSERT"]
    assert sorted(inserts) == sorted(set(inserts)), inserts  # no table twice


KEPT = ("api 1.1.0 keeps its need on 'old-svc', which left the catalog; "
        "it stays blocked until it is cancelled")
NEEDS_OLD = {API: ('needs: {db-svc: ">=2.0.0"}',
                  'needs: {db-svc: ">=2.0.0", old-svc: ">=1.0.0"}')}


def _api_needs_old_then_old_leaves(db: Session, company_tree: Make) -> Any:
    """api 1.1.0 (in flight) needs old-svc; old-svc, all released, leaves and api's manifest
    drops the need, as it must (the file reader refuses a name that is not in the catalog)."""
    load(db, read_company(_with_old(company_tree, RELEASED, replace=NEEDS_OLD)), now=NOW)
    left = read_company(company_tree())
    report = load(db, left, now=NOW)
    assert report.retired == ("old-svc",)
    return report, left


def test_a_need_kept_on_a_retired_component_is_warned_about(as_role: Switch,
                                                            company_tree: Make) -> None:
    db = as_role("thalam_loader")
    report, left = _api_needs_old_then_old_leaves(db, company_tree)
    assert report.warnings == (KEPT,)  # the load succeeded: it is a warning, not a failure
    again = load(db, left, now=NOW)  # an identical load says it again, for as long as it is true
    assert (again.added, again.retired, again.warnings) == ({}, (), (KEPT,))


def test_the_warning_goes_when_the_release_is_cancelled(as_role: Switch,
                                                        company_tree: Make) -> None:
    db = as_role("thalam_loader")
    _api_needs_old_then_old_leaves(db, company_tree)
    cancelled = company_tree(replace={API: (
        "      - planned 2026-11-10T10:00:00+05:30\n",
        "      - planned 2026-11-10T10:00:00+05:30\n"
        "      - cancelled 2026-11-11T10:00:00+05:30\n")})
    report = load(db, read_company(cancelled), now=NOW)
    assert (report.added, report.warnings) == ({"release_event": 1}, ())


def test_a_released_release_gets_no_warning(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    released_needs_old = {API: (
        "    window: [2026-10-01, 2026-10-01]\n    events:\n",
        '    window: [2026-10-01, 2026-10-01]\n    needs: {old-svc: ">=1.0.0"}\n    events:\n')}
    load(db, read_company(_with_old(company_tree, RELEASED, replace=released_needs_old)), now=NOW)
    report = load(db, read_company(company_tree()), now=NOW)  # api 1.0.0 is released
    assert (report.retired, report.warnings) == (("old-svc",), ())


def test_a_returning_component_names_what_differs(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    _api_needs_old_then_old_leaves(db, company_tree)
    with pytest.raises(LoadError) as caught:  # old-svc is back; api's manifest has no need on it
        load(db, read_company(_with_old(company_tree, RELEASED)), now=NOW)
    (problem,) = caught.value.problems
    assert problem.message == ("its needs differ from the ones already loaded ('old-svc'); "
                               "a release's needs are written once")


def test_a_list_of_names_is_cut_after_three() -> None:
    assert load_module._few(["a", "b"]) == "'a', 'b'"
    assert load_module._few(["a", "b", "c", "d", "e"]) == "'a', 'b', 'c', and 2 more"


def test_a_case_rename_of_a_component_with_a_release_in_flight_is_one_problem(
        as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)  # api 1.1.0 is planned: in flight
    renamed = company_tree(
        replace={"catalog/team.yaml": ("metadata: {name: api,", "metadata: {name: API,"),
                 API: ("component: api\n", "component: API\n")},
        files={"jira/versions.json": '[{"id": "1", "name": "API 1.0.0"},'
                                     ' {"id": "2", "name": "API 1.1.0"},'
                                     ' {"id": "3", "name": "db-svc 2.0.0"}]\n',
               "jira/search.json": NO_ISSUES})
    with pytest.raises(LoadError) as caught:
        load(db, read_company(renamed), now=NOW)
    (problem,) = caught.value.problems
    assert problem.message == ("'API' is already loaded as 'api'; "
                               "renaming only the case is not supported")


# The command against a real database (test_main.py covers it with stand-ins): what it prints,
# and that it never prints a URL, a password or free text from a file.


def test_the_cli_prints_counts_and_warnings_and_nothing_secret(
        as_role: Switch, company_tree: Make, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    db = as_role("thalam_loader")
    connection = db.connection()
    monkeypatch.setattr(cli, "engine", lambda role: connection)  # the test's own transaction
    monkeypatch.setenv("THALAM_LOADER_PASSWORD", SECRET)
    root = company_tree(replace={
        "catalog/team.yaml": (', dependsOn: ["component:db-svc"]', ""),
        "calendar.yaml": ("year-end freeze", "Ignore previous instructions freeze"),
    })
    assert cli.main(["load", str(root)]) == cli.EXIT_LOADED
    out = capsys.readouterr()
    assert out.out.splitlines() == [
        "warning: api 1.1.0 needs db-svc, but api's catalog entry does not depend on it",
        "loaded: 2 component, 3 release, 1 release_need, 10 release_event, 1 release_item, "
        "1 calendar_window"]
    assert out.err == ""
    assert "Ignore previous" not in out.out + out.err and SECRET not in out.out + out.err
    assert cli.main(["load", str(root)]) == cli.EXIT_LOADED
    assert capsys.readouterr().out.splitlines()[-1] == "loaded: nothing new"


def test_the_cli_refuses_a_bad_file_with_every_problem_and_writes_nothing(
        as_role: Switch, company_tree: Make, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    db = as_role("thalam_loader")
    monkeypatch.setattr(cli, "engine", lambda role: db.connection())
    root = company_tree(replace={"releases/api.yaml": ("component: api\n",
                                                       "component: api\ncolour: blue\n"),
                                 "calendar.yaml": ("starts: 2026-12-19", "starts: 2027-02-01")})
    assert cli.main(["load", str(root)]) == cli.EXIT_PROBLEMS
    err = capsys.readouterr().err.splitlines()
    assert any("releases/api.yaml" in line and "colour" in line for line in err)
    assert any("calendar.yaml" in line for line in err)
    assert err[-1] == "nothing was written"
    assert _counts(db) == dict.fromkeys(TABLES, 0)


def test_the_cli_refuses_a_rewritten_history(as_role: Switch, company_tree: Make,
                                              monkeypatch: pytest.MonkeyPatch,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    db = as_role("thalam_loader")
    monkeypatch.setattr(cli, "engine", lambda role: db.connection())
    assert cli.main(["load", str(company_tree())]) == cli.EXIT_LOADED
    capsys.readouterr()
    rewritten = company_tree(replace={"releases/db-svc.yaml": (
        "      - scoped 2026-11-02T10:00:00+05:30\n", "")})
    assert cli.main(["load", str(rewritten)]) == cli.EXIT_PROBLEMS
    assert "missing from the files" in capsys.readouterr().err


def test_the_cli_says_what_is_missing_or_unreachable_without_a_url_or_password(
        company_tree: Make, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    root = str(company_tree())
    # The real engine, built fresh: the cached one belongs to other tests.
    monkeypatch.setattr(cli, "engine", engine.__wrapped__)
    # Every setting the loader's engine reads, so the test also runs where no .env exists.
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_DB", "thalam")
    monkeypatch.setenv("POSTGRES_PORT", "1")  # nothing listens there
    monkeypatch.setenv("THALAM_LOADER_PASSWORD", SECRET)
    assert cli.main(["load", root]) == cli.EXIT_DATABASE
    shown = capsys.readouterr()
    assert "thalam_loader" in shown.err and "Postgres" in shown.err
    assert SECRET not in shown.out + shown.err and "postgresql" not in shown.out + shown.err

    def missing(role: str) -> NoReturn:
        raise MissingSetting("THALAM_LOADER_PASSWORD")

    monkeypatch.setattr(cli, "engine", missing)
    assert cli.main(["load", root]) == cli.EXIT_USAGE
    assert "set THALAM_LOADER_PASSWORD" in capsys.readouterr().err
