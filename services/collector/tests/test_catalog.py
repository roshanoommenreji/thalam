"""Backstage catalog files -> components, and the mirror in Postgres (SPEC-002-R4)."""
# covers: SPEC-002-R4

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from thalam_collector.catalog import DESCRIPTION_CAP, read_catalog
from thalam_collector.company import read_company
from thalam_collector.load import load
from thalam_collector.problems import Problem
from thalam_shared import models

GROUP = """\
apiVersion: backstage.io/v1alpha1
kind: Group
metadata: {name: team-a}
spec: {type: team}
"""

NO_COMPONENT = Problem("catalog/", "(folder)", "no Component in the catalog")
EMPTY = Problem("catalog/empty.yaml", "(file)", "the file is empty")
SUBFOLDER = "subfolders of catalog/ are not read: move its files up"


def _component(name: str, *, owner: str = "group:team-a", depends: str = "[]",
               description: str = "A service.", extra: str = "") -> str:
    return f"""\
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {{name: {name}, description: {description}{extra}}}
spec: {{type: service, lifecycle: production, owner: {owner}, dependsOn: {depends}}}
"""


def _write(tmp_path: Path, *docs: str, name: str = "team.yaml") -> Path:
    folder = tmp_path / "catalog"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("---\n".join(docs), encoding="utf-8")
    return tmp_path


def test_several_documents_in_one_file(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api", depends='["component:db-svc"]'),
                  _component("db-svc", owner="team-a"))
    catalog, problems = read_catalog(root)
    assert problems == []
    assert catalog.groups == frozenset({"team-a"})
    api = next(c for c in catalog.components if c.name == "api")
    assert (api.owner, api.depends_on, api.file) == ("team-a", ("db-svc",), "catalog/team.yaml")


def test_other_kinds_are_skipped(tmp_path: Path) -> None:
    api_doc = "apiVersion: backstage.io/v1alpha1\nkind: API\nmetadata: {name: x}\nspec: {}\n"
    catalog, problems = read_catalog(_write(tmp_path, GROUP, _component("api"), api_doc))
    assert problems == []
    assert [c.name for c in catalog.components] == ["api"]


def test_yaml_tags_are_never_run(tmp_path: Path) -> None:
    marker = tmp_path / "marker"
    planted = f"!!python/object/apply:builtins.open ['{marker.as_posix()}', 'w']\n"
    _, problems = read_catalog(_write(tmp_path, planted))
    file_problems = [p for p in problems if p.field == "(file)"]
    assert len(file_problems) == 1
    assert file_problems[0].message.startswith("not valid YAML")
    assert not marker.exists()


def test_a_yaml_error_names_the_line_and_the_real_problem(tmp_path: Path) -> None:
    _, problems = read_catalog(_write(tmp_path, "a: 1\n\tb: 2\n"))
    (found,) = [p for p in problems if p.field == "(file)"]
    assert found.file == "catalog/team.yaml"
    # The wording after the line number differs between libyaml and the pure-Python parser.
    assert found.message.startswith("not valid YAML at line 2: ")


HOSTILE = [
    pytest.param("bad.yaml", b"description: \xff\xfe\x80\n", "not UTF-8", id="not-utf8"),
    pytest.param("big.yaml", b"# " + b"x" * 1_048_576 + b"\n", "larger than 1 MiB", id="too-big"),
    pytest.param("deep.yaml", b"[" * 20_000, "not valid YAML", id="deeply-nested"),
    pytest.param("date.yaml", b"description: 2024-13-45\n",
                 "not valid YAML: a value could not be read (ValueError)", id="bad-timestamp"),
    pytest.param("tag.yaml", b"a: !!timestamp zzz\n",
                 "not valid YAML: a value could not be read (AttributeError)",
                 id="bad-tagged-scalar"),
    pytest.param("old.yml", b"kind: Group\n",
                 "only .yaml files are read: rename it to .yaml", id="yml-extension"),
]


@pytest.mark.parametrize(("name", "content", "message"), HOSTILE)
def test_a_hostile_file_is_one_problem_and_the_rest_still_load(
        tmp_path: Path, name: str, content: bytes, message: str) -> None:
    root = _write(tmp_path, GROUP, _component("api"))
    (root / "catalog" / name).write_bytes(content)
    catalog, problems = read_catalog(root)
    assert [(p.file, p.field) for p in problems] == [(f"catalog/{name}", "(file)")]
    assert problems[0].message.startswith(message)  # libyaml and PyYAML word some errors apart
    assert [c.name for c in catalog.components] == ["api"]


def test_a_subfolder_is_refused_and_never_read(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api"))
    for folder in ("nested.yaml", "sub"):  # "kind: component" is a problem if anything reads it
        (root / "catalog" / folder).mkdir()
        (root / "catalog" / folder / "inner.yaml").write_text("kind: component\n", encoding="utf-8")
    catalog, problems = read_catalog(root)
    assert problems == [Problem("catalog/nested.yaml/", "(folder)", SUBFOLDER),
                        Problem("catalog/sub/", "(folder)", SUBFOLDER)]
    assert [c.name for c in catalog.components] == ["api"]


def test_a_subfolder_name_is_printed_flat(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api"))
    (root / "catalog" / ("a" + chr(0x202E) + "b")).mkdir()  # a right-to-left override
    assert read_catalog(root)[1] == [Problem("catalog/a b/", "(folder)", SUBFOLDER)]


def test_a_huge_reference_is_one_short_problem(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("web"),
                  _component("api", depends=f'["{"x" * 100_000}"]'))
    _, problems = read_catalog(root)
    assert len(problems) == 1
    assert problems[0].field == "documents[2].spec.dependsOn[0]"
    assert len(problems[0].message) < 500


def test_names_follow_backstage(tmp_path: Path) -> None:
    _, problems = read_catalog(_write(tmp_path, GROUP, _component("Not A Name")))
    assert any(p.field == "documents[1].metadata.name" for p in problems)


def test_the_owner_must_be_a_group_in_the_catalog(tmp_path: Path) -> None:
    _, problems = read_catalog(_write(tmp_path, GROUP, _component("api", owner="group:nobody")))
    assert [(p.field, p.message) for p in problems] == [
        ("documents[1].spec.owner", "no Group named 'nobody' in the catalog")]


def test_every_dependency_must_be_a_component_in_the_catalog(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP,
                  _component("api", depends='["component:ghost", "db-svc", "resource:db"]'))
    _, problems = read_catalog(root)
    assert [(p.field, p.message) for p in problems] == [
        ("documents[1].spec.dependsOn[0]", "no Component named 'ghost' in the catalog"),
        ("documents[1].spec.dependsOn[1]", "'db-svc' is not component:<name>"),
        ("documents[1].spec.dependsOn[2]", "'resource:db' is not component:<name>")]


def test_a_reference_with_a_trailing_newline_is_refused(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api", depends='["component:api2\\n"]'),
                  _component("api2"))
    _, problems = read_catalog(root)
    assert [(p.field, p.message) for p in problems] == [
        ("documents[1].spec.dependsOn[0]", "'component:api2\\n' is not component:<name>")]


def test_a_component_cannot_depend_on_itself(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api", depends='["component:api"]'))
    _, problems = read_catalog(root)
    assert problems == [Problem("catalog/team.yaml", "documents[1].spec.dependsOn[0]",
                                "a component cannot depend on itself")]


def test_every_later_copy_of_a_component_is_reported_at_its_own_place(tmp_path: Path) -> None:
    _write(tmp_path, GROUP, _component("api"), name="a.yaml")
    root = _write(tmp_path, _component("API"), _component("api"), name="b.yaml")
    _, problems = read_catalog(root)
    assert problems == [
        Problem("catalog/b.yaml", "documents[0].metadata.name",
                "'API' is defined twice (first at catalog/a.yaml documents[1])"),
        Problem("catalog/b.yaml", "documents[1].metadata.name",
                "'api' is defined twice (first at catalog/a.yaml documents[1])")]


def test_a_duplicate_group_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, GROUP, _component("api"), name="a.yaml")
    root = _write(tmp_path, GROUP.replace("team-a", "TEAM-A"), name="b.yaml")
    assert read_catalog(root)[1] == [
        Problem("catalog/b.yaml", "documents[0].metadata.name",
                "'TEAM-A' is defined twice (first at catalog/a.yaml documents[0])")]


def test_names_compare_without_regard_to_case(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api"),
                  _component("web", owner="group:TEAM-A", depends='["component:API"]'))
    catalog, problems = read_catalog(root)
    assert problems == []
    web = next(c for c in catalog.components if c.name == "web")
    assert (web.owner, web.depends_on) == ("team-a", ("api",))


def test_a_self_dependency_is_found_whatever_the_case(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api", depends='["component:API"]'))
    assert [p.message for p in read_catalog(root)[1]] == ["a component cannot depend on itself"]


def test_only_the_default_namespace_is_read(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api", extra=", namespace: other"))
    assert read_catalog(root)[1] == [
        Problem("catalog/team.yaml", "documents[1].metadata.namespace",
                "only the default namespace is read")]


def test_descriptions_are_capped(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api", description="x" * 5000))
    catalog, _ = read_catalog(root)
    assert len(catalog.components[0].description) == DESCRIPTION_CAP


def test_descriptions_are_flattened_to_one_line_of_plain_text(tmp_path: Path) -> None:
    # libyaml refuses a YAML-escaped lone surrogate, so a zero-width space stands in for one.
    raw = '"a\\x00b\\x1bc\\nd\\u2028e\\u200bf   g"'
    catalog, problems = read_catalog(_write(tmp_path, GROUP, _component("api", description=raw)))
    assert problems == []
    assert catalog.components[0].description == "a b c d e f g"


def test_a_description_keeps_the_joiner_that_spells_a_malayalam_letter(tmp_path: Path) -> None:
    # YAML escapes: na, virama, ZWJ (the chillu letter), a space and ma. Flatten keeps them whole.
    raw = '"\\u0d28\\u0d4d\\u200d \\u0d2e"'
    catalog, problems = read_catalog(_write(tmp_path, GROUP, _component("api", description=raw)))
    assert problems == []
    assert catalog.components[0].description == "\u0d28\u0d4d\u200d \u0d2e"


def test_an_empty_description_is_an_empty_string(tmp_path: Path) -> None:
    catalog, problems = read_catalog(_write(tmp_path, GROUP, _component("api", description="")))
    assert problems == []
    assert catalog.components[0].description == ""


def test_a_document_with_a_bad_kind_never_vanishes(tmp_path: Path) -> None:
    docs = ["metadata: {name: x}\n", "kind: 3\n", "kind: component\nmetadata: {name: y}\n",
            "kind: GROUP\nmetadata: {name: z}\n"]
    _, problems = read_catalog(_write(tmp_path, GROUP, _component("api"), *docs))
    assert [(p.field, p.message) for p in problems] == [
        ("documents[2].kind", "kind must be a string such as 'Component'"),
        ("documents[3].kind", "kind must be a string such as 'Component'"),
        ("documents[4].kind", "kind must be exactly 'Component'"),
        ("documents[5].kind", "kind must be exactly 'Group'")]


def test_an_empty_document_is_skipped(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, "", _component("api"), "")
    catalog, problems = read_catalog(root)
    assert problems == []
    assert [c.name for c in catalog.components] == ["api"]


def test_a_catalog_with_no_component_fails(tmp_path: Path) -> None:
    assert read_catalog(_write(tmp_path, GROUP))[1] == [NO_COMPONENT]


def test_a_catalog_of_empty_files_fails(tmp_path: Path) -> None:
    assert read_catalog(_write(tmp_path, "", name="empty.yaml"))[1] == [EMPTY, NO_COMPONENT]
    assert read_catalog(_write(tmp_path, "# only a comment\n", name="empty.yaml"))[1] == [
        EMPTY, NO_COMPONENT]


def test_an_empty_file_beside_good_ones_is_a_problem_at_that_file(tmp_path: Path) -> None:
    root = _write(tmp_path, GROUP, _component("api"))
    (root / "catalog" / "empty.yaml").write_text("", encoding="utf-8")
    (root / "catalog" / "zz-notes.yaml").write_text("# nothing yet\n", encoding="utf-8")
    catalog, problems = read_catalog(root)
    assert problems == [EMPTY, Problem("catalog/zz-notes.yaml", "(file)", "the file is empty")]
    assert [c.name for c in catalog.components] == ["api"]


def test_a_file_with_only_a_group_is_not_empty(tmp_path: Path) -> None:
    _write(tmp_path, GROUP, name="groups.yaml")
    root = _write(tmp_path, _component("api"), name="api.yaml")
    assert read_catalog(root)[1] == []


def test_no_catalog_files_is_a_problem(tmp_path: Path) -> None:
    _, problems = read_catalog(tmp_path)
    assert [p.file for p in problems] == ["catalog/"]


NOW = datetime(2026, 11, 23, tzinfo=UTC)
OLD = """\
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: old-svc}
spec: {type: service, lifecycle: deprecated, owner: team-a, dependsOn: ["component:db-svc"]}
"""


def _components(db: Session) -> list[tuple[str, str, str | None]]:
    return sorted((c.name, c.description, None if c.retired_at is None else "retired")
                  for c in db.scalars(select(models.Component)))


def _edges(db: Session) -> set[tuple[int, int]]:
    rows = db.execute(select(models.Dependency.src_id, models.Dependency.dst_id))
    return {(src, dst) for src, dst in rows}


def _ids(db: Session) -> dict[str, int]:
    return {c.name: c.id for c in db.scalars(select(models.Component))}


def _retired_at(db: Session) -> datetime | None:
    return db.scalars(select(models.Component.retired_at)
                      .where(models.Component.name == "old-svc")).one()


def test_the_mirror_follows_the_catalog(as_role: Callable[[str | None], Session],
                                        company_tree: Callable[..., Path]) -> None:
    db = as_role("thalam_loader")
    first = company_tree(replace={"catalog/team.yaml": ("owner: team-a}\n",
                                                        "owner: team-a}\n" + OLD)})
    load(db, read_company(first), now=NOW)
    once = (_components(db), _edges(db))
    ids = _ids(db)
    assert _edges(db) == {(ids["api"], ids["db-svc"]), (ids["old-svc"], ids["db-svc"])}
    assert load(db, read_company(first), now=NOW).added == {}
    assert (_components(db), _edges(db)) == once  # the same files twice change nothing
    later = company_tree()  # old-svc has left the catalog; api -> db-svc is still declared
    report = load(db, read_company(later), now=NOW)
    assert report.retired == ("old-svc",)
    assert ("old-svc", "", "retired") in _components(db)  # retired, never deleted
    assert _ids(db) == ids  # nobody was renumbered or recreated
    assert _edges(db) == {(ids["api"], ids["db-svc"])}  # old-svc's edge went, api's stayed
    load(db, read_company(later), now=datetime(2026, 12, 1, tzinfo=UTC))
    assert _retired_at(db) == NOW  # a retirement is dated by the load that noticed it, once


LATER = datetime(2026, 11, 24, tzinfo=UTC)
TEAM = "catalog/team.yaml"
WITH_OLD = ("owner: team-a}\n", "owner: team-a}\n" + OLD)  # the group, then one more component
FLIPPED = """apiVersion: backstage.io/v1alpha1
kind: Group
metadata: {name: team-a}
spec: {type: team}
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: api, description: The API.}
spec: {type: service, lifecycle: production, owner: group:team-a}
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: db-svc}
spec: {type: service, lifecycle: production, owner: team-a, dependsOn: ["component:api"]}
"""
Switch = Callable[[str | None], Session]
Make = Callable[..., Path]


def test_a_retired_component_keeps_its_row_and_may_come_back(as_role: Switch,
                                                              company_tree: Make) -> None:
    db = as_role("thalam_loader")
    with_old = company_tree(replace={TEAM: WITH_OLD})
    load(db, read_company(with_old), now=NOW)
    old_id = _ids(db)["old-svc"]
    without = company_tree()
    assert load(db, read_company(without), now=NOW).retired == ("old-svc",)
    row = db.scalars(select(models.Component).where(models.Component.id == old_id)).one()
    assert row.retired_at == NOW
    # Loading again keeps the first retirement time, and the row is the same row.
    assert load(db, read_company(without), now=LATER).retired == ()
    db.refresh(row)
    assert row.retired_at == NOW
    load(db, read_company(with_old), now=LATER)  # it returns to the catalog
    assert _ids(db)["old-svc"] == old_id
    db.refresh(row)
    assert row.retired_at is None


def test_the_mirror_updates_what_changed_and_keeps_the_row(as_role: Switch,
                                                            company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    ids = _ids(db)
    changed = company_tree(replace={TEAM: ("description: The API.", "description: A new API.")})
    assert load(db, read_company(changed), now=NOW).added == {}
    assert ("api", "A new API.", None) in _components(db)
    assert _ids(db) == ids  # the same rows; a name is never renamed (K2: no UPDATE of name)


def test_the_edge_set_is_replaced(as_role: Switch, company_tree: Make) -> None:
    db = as_role("thalam_loader")
    load(db, read_company(company_tree()), now=NOW)
    ids = _ids(db)
    assert _edges(db) == {(ids["api"], ids["db-svc"])}
    flipped = company_tree(files={TEAM: FLIPPED})
    assert load(db, read_company(flipped), now=NOW).added == {"dependency": 1}
    assert _edges(db) == {(ids["db-svc"], ids["api"])}  # the old edge is gone, the new one is in
