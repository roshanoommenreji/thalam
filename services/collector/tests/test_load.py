"""A load writes nothing on any problem, adds only what is new, never changes history
(SPEC-002-R6, R7). The database tests run as thalam_loader, so the grants (K2) are proved enough:
a loader that tried to UPDATE or DELETE a written-once row would fail with "permission denied"."""
# covers: SPEC-002-R6, SPEC-002-R7

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import NoReturn

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from thalam_collector import __main__ as cli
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
    before, history = _counts(db), _history(db)
    assert load(db, company, now=NOW).added == {}
    assert _counts(db) == before
    assert _history(db) == history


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
    before, history = _counts(db), _history(db)
    rewritten = company_tree(replace={
        "releases/db-svc.yaml": ("      - scoped 2026-11-02T10:00:00+05:30\n", ""),
        "catalog/team.yaml": ("description: The API.", "description: Changed."),
    })
    with pytest.raises(LoadError) as caught:
        load(db, read_company(rewritten), now=NOW)
    problem = caught.value.problems[0]
    assert "missing from the files" in str(problem)
    assert problem.file == "releases/db-svc.yaml" and problem.field == "db-svc 2.0.0"
    assert _counts(db) == before and _history(db) == history
    api = db.scalars(select(models.Component).where(models.Component.name == "api")).one()
    assert api.description == "The API."  # not even the mirror moved


def test_a_vanished_release_fails(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _counts(db)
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
    assert _counts(db) == before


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
    assert cli.main(["load", str(root)]) == 0
    out = capsys.readouterr()
    assert out.out.splitlines() == [
        "warning: api 1.1.0 needs db-svc, but api's catalog entry does not depend on it",
        "loaded: 2 component, 3 release, 1 release_need, 10 release_event, 1 release_item, "
        "1 calendar_window"]
    assert out.err == ""
    assert "Ignore previous" not in out.out + out.err and SECRET not in out.out + out.err
    assert cli.main(["load", str(root)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "loaded: nothing new"


def test_the_cli_refuses_a_bad_file_with_every_problem_and_writes_nothing(
        as_role: Switch, company_tree: Make, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    db = as_role("thalam_loader")
    monkeypatch.setattr(cli, "engine", lambda role: db.connection())
    root = company_tree(replace={"releases/api.yaml": ("component: api\n",
                                                       "component: api\ncolour: blue\n"),
                                 "calendar.yaml": ("starts: 2026-12-19", "starts: 2027-02-01")})
    assert cli.main(["load", str(root)]) == 1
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
    assert cli.main(["load", str(company_tree())]) == 0
    capsys.readouterr()
    rewritten = company_tree(replace={"releases/db-svc.yaml": (
        "      - scoped 2026-11-02T10:00:00+05:30\n", "")})
    assert cli.main(["load", str(rewritten)]) == 1
    assert "missing from the files" in capsys.readouterr().err


def test_the_cli_says_what_is_missing_or_unreachable_without_a_url_or_password(
        company_tree: Make, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    root = str(company_tree())
    # The real engine, built fresh: the cached one belongs to other tests.
    monkeypatch.setattr(cli, "engine", engine.__wrapped__)
    monkeypatch.setenv("POSTGRES_PORT", "1")  # nothing listens there
    monkeypatch.setenv("THALAM_LOADER_PASSWORD", SECRET)
    assert cli.main(["load", root]) == 1
    shown = capsys.readouterr()
    assert "thalam_loader" in shown.err and "Postgres" in shown.err
    assert SECRET not in shown.out + shown.err and "postgresql" not in shown.out + shown.err

    def missing(role: str) -> NoReturn:
        raise MissingSetting("THALAM_LOADER_PASSWORD")

    monkeypatch.setattr(cli, "engine", missing)
    assert cli.main(["load", root]) == 2
    assert "set THALAM_LOADER_PASSWORD" in capsys.readouterr().err
