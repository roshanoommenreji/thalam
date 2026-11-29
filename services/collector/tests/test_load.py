"""A load writes nothing on any problem, adds only what is new, never changes history
(SPEC-002-R6, R7). The database tests run as thalam_loader, so the grants are proved enough."""
# covers: SPEC-002-R6, SPEC-002-R7

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from thalam_collector.company import read_company
from thalam_collector.load import TABLES, load
from thalam_collector.problems import LoadError
from thalam_shared import models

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


def _counts(db: Session) -> dict[str, int]:
    return {name: db.scalar(select(func.count()).select_from(model)) or 0
            for name, model in TABLES.items()}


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
    before = _counts(db)
    assert load(db, company, now=NOW).added == {}
    assert _counts(db) == before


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


def test_a_rewritten_history_fails_and_writes_nothing(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    before = _counts(db)
    rewritten = company_tree(replace={
        "releases/db-svc.yaml": ("      - scoped 2026-11-02T10:00:00+05:30\n", ""),
        "catalog/team.yaml": ("description: The API.", "description: Changed."),
    })
    with pytest.raises(LoadError) as caught:
        load(db, read_company(rewritten), now=NOW)
    assert "missing from the files" in str(caught.value.problems[0])
    assert _counts(db) == before
    api = db.scalars(select(models.Component).where(models.Component.name == "api")).one()
    assert api.description == "The API."


def test_a_vanished_release_fails(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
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


def test_a_warning_still_loads(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    root = company_tree(replace={"catalog/team.yaml": (', dependsOn: ["component:db-svc"]', "")})
    report = load(db, read_company(root), now=NOW)
    assert report.warnings == (
        "api 1.1.0 needs db-svc, but api's catalog entry does not depend on it",)
    assert report.added["release_need"] == 1
