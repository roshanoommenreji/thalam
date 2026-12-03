"""Release manifests, Jira-shaped files and the calendar (SPEC-002-R5)."""
# covers: SPEC-002-R5

from __future__ import annotations

import json
import unicodedata
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from thalam_collector.company import SUMMARY_CAP, read_company, to_graph
from thalam_collector.problems import LoadError
from thalam_shared.graph import Window, prod_version

Make = Callable[..., Path]


def test_a_valid_company(company_tree: Make) -> None:
    company = read_company(company_tree())
    by_label = {f"{r.component} {r.version}": r for r in company.releases}
    assert sorted(by_label) == ["api 1.0.0", "api 1.1.0", "db-svc 2.0.0"]
    assert by_label["api 1.1.0"].needs == (("db-svc", ">=2.0.0"),)
    assert by_label["api 1.1.0"].jira_version_id == "2"
    assert [e.state for e in by_label["api 1.0.0"].events][-1] == "released"
    assert by_label["api 1.0.0"].events[0].window == (date(2026, 10, 1), date(2026, 10, 1))
    assert [(i.jira_key, i.component, i.version, i.status) for i in company.items] == [
        ("API-1", "api", "1.1.0", "In Progress")]
    assert [(w.name, w.kind) for w in company.windows] == [("year-end freeze", "freeze")]
    assert company.warnings == ()


def test_a_replan_moves_the_window(company_tree: Make) -> None:
    root = company_tree(replace={"releases/db-svc.yaml": (
        "      - scoped 2026-11-02T10:00:00+05:30\n",
        "      - scoped 2026-11-02T10:00:00+05:30\n"
        "      - replan 2026-11-05T10:00:00+05:30 2026-11-24 2026-11-25\n")})
    db_svc = next(r for r in read_company(root).releases if r.component == "db-svc")
    assert db_svc.events[-1].kind == "replan"
    assert db_svc.events[-1].window == (date(2026, 11, 24), date(2026, 11, 25))


def test_a_manifest_refuses_unknown_fields(company_tree: Make) -> None:
    root = company_tree(replace={"releases/api.yaml": ("component: api\n",
                                                       "component: api\ncolour: blue\n")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    # The manifest is skipped, and its Jira versions are not blamed for it (one cause, one problem).
    assert [(p.file, p.field) for p in caught.value.problems] == [("releases/api.yaml", "colour")]


@pytest.mark.parametrize("bad", ["~=2.0", "==2.*", "soon"])
def test_ranges_use_comparison_operators_only(company_tree: Make, bad: str) -> None:
    root = company_tree(replace={"releases/api.yaml": ('">=2.0.0"', f'"{bad}"')})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert caught.value.problems[0].field == "releases[1].needs.db-svc"
    assert repr(bad) in caught.value.problems[0].message  # it says which range it refused


def test_jira_extra_fields_are_ignored_and_summaries_capped(company_tree: Make) -> None:
    root = company_tree(replace={"jira/search.json": (
        '"Call the new db endpoint"', '"' + "s" * 400 + '", "priority": {"name": "High"}')})
    item = read_company(root).items[0]
    assert len(item.summary) == SUMMARY_CAP == 255


def test_a_need_outside_the_catalog_edge_loads_with_a_warning(company_tree: Make) -> None:
    root = company_tree(replace={"catalog/team.yaml": (', dependsOn: ["component:db-svc"]', "")})
    assert read_company(root).warnings == (
        "api 1.1.0 needs db-svc, but api's catalog entry does not depend on it",)


# --- Hardening (review of THL-34): no file may crash the load, and every cause is one problem ---


def _where(caught: pytest.ExceptionInfo[LoadError]) -> list[tuple[str, str]]:
    return [(p.file, p.field) for p in caught.value.problems]


def test_an_impossible_date_in_the_calendar_is_a_problem(company_tree: Make) -> None:
    root = company_tree(replace={"calendar.yaml": ("2026-12-19", "2026-13-19")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert _where(caught) == [("calendar.yaml", "(file)")]
    assert caught.value.problems[0].message.startswith("not valid YAML")


def test_an_impossible_date_in_a_release_window_is_a_problem(company_tree: Make) -> None:
    root = company_tree(replace={"releases/api.yaml": (
        "window: [2026-12-01, 2026-12-01]", "window: [2026-13-01, 2026-12-01]")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert _where(caught) == [("releases/api.yaml", "(file)")]


@pytest.mark.parametrize("name", ["releases/api.yaml", "jira/search.json", "jira/versions.json"])
def test_a_file_that_is_not_utf8_is_a_problem(company_tree: Make, name: str) -> None:
    root = company_tree()
    (root / name).write_bytes(b"\xff\xfe not text\n")
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [p.message for p in caught.value.problems if p.file == name] == ["not UTF-8"]
    assert (name, "(file)") in _where(caught)


def test_malformed_json_names_the_file(company_tree: Make) -> None:
    root = company_tree(files={"jira/search.json": '{"issues": [\n'})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert _where(caught) == [("jira/search.json", "(file)")]
    assert caught.value.problems[0].message.startswith("not valid JSON at line ")


def test_an_empty_manifest_is_a_problem(company_tree: Make) -> None:
    with pytest.raises(LoadError) as caught:
        read_company(company_tree(files={"releases/api.yaml": ""}))
    assert [(p.file, p.field, p.message) for p in caught.value.problems] == [
        ("releases/api.yaml", "(file)", "the file is empty")]


def test_a_two_document_manifest_is_a_problem(company_tree: Make) -> None:
    text = "component: api\nreleases: []\n---\ncomponent: api\nreleases: []\n"
    with pytest.raises(LoadError) as caught:
        read_company(company_tree(files={"releases/api.yaml": text}))
    assert [(p.file, p.field, p.message) for p in caught.value.problems] == [
        ("releases/api.yaml", "(file)", "one document per file")]


def test_a_top_level_type_error_says_which_file(company_tree: Make) -> None:
    root = company_tree(files={"releases/db-svc.yaml": "- a\n- b\n", "jira/search.json": "[]\n"})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert sorted(_where(caught)) == [("jira/search.json", "(file)"),
                                      ("releases/db-svc.yaml", "(file)")]


def _search(*issues: dict[str, object]) -> str:
    return json.dumps({"issues": list(issues)})


def _issue(key: str, *ids: str) -> dict[str, object]:
    return {"key": key, "fields": {"summary": "s", "status": {"name": "To Do"},
                                   "fixVersions": [{"id": i} for i in ids]}}


def test_a_jira_key_listed_twice_for_a_release_is_a_problem(company_tree: Make) -> None:
    root = company_tree(files={"jira/search.json": _search(_issue("API-1", "2"),
                                                           _issue("API-1", "2"))})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.file, p.field, p.message) for p in caught.value.problems] == [
        ("jira/search.json", "issues[1].fields.fixVersions[0]",
         "API-1 is listed twice for api 1.1.0")]


def test_one_issue_naming_a_fix_version_twice_is_a_problem(company_tree: Make) -> None:
    root = company_tree(files={"jira/search.json": _search(_issue("API-1", "2", "2"))})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.field, p.message) for p in caught.value.problems] == [
        ("issues[0].fields.fixVersions[1]", "API-1 is listed twice for api 1.1.0")]


def test_one_issue_may_belong_to_two_releases(company_tree: Make) -> None:
    root = company_tree(files={"jira/search.json": _search(_issue("API-1", "2", "3"))})
    assert [(i.component, i.version) for i in read_company(root).items] == [
        ("api", "1.1.0"), ("db-svc", "2.0.0")]


def test_a_fix_version_that_names_no_jira_version_is_a_problem(company_tree: Make) -> None:
    root = company_tree(files={"jira/search.json": _search(_issue("API-1", "9"))})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.file, p.field) for p in caught.value.problems] == [
        ("jira/search.json", "issues[0].fields.fixVersions[0]")]
    assert "no Jira version with id '9'" in caught.value.problems[0].message


def test_no_manifests_is_one_problem(company_tree: Make) -> None:
    root = company_tree(files={"releases/api.yaml": None, "releases/db-svc.yaml": None})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.file, p.field, p.message) for p in caught.value.problems] == [
        ("releases/", "(folder)", "no release manifests")]


def test_a_yml_manifest_is_refused_not_skipped(company_tree: Make) -> None:
    root = company_tree()
    (root / "releases/api.yaml").rename(root / "releases/api.yml")
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.file, p.field, p.message) for p in caught.value.problems] == [
        ("releases/api.yml", "(file)", "only .yaml files are read: rename it to .yaml")]


def test_a_folder_named_like_a_manifest_is_not_read(company_tree: Make) -> None:
    root = company_tree()
    (root / "releases/old.yaml").mkdir()
    assert len(read_company(root).releases) == 3


def test_summary_and_status_are_flattened_to_plain_text(company_tree: Make) -> None:
    # NUL, ESC and a newline are control characters; U+202E reorders text when printed, so it is
    # flattened too (thalam_collector.text decides this once for every untrusted string).
    ugly = "a\x1bb\x00c\nd\u202ee"
    root = company_tree(replace={
        "jira/search.json": ('"Call the new db endpoint"', json.dumps(ugly))})
    assert read_company(root).items[0].summary == "a b c d e"
    root = company_tree(replace={"jira/search.json": ('"In Progress"', json.dumps("In\x00\nP"))})
    assert read_company(root).items[0].status == "In P"


_LONG = "x" * 1000
_BIG_ECHOES = [
    ("jira/versions.json", '"name": "api 1.1.0"', f'"name": "{_LONG}"'),
    ("releases/api.yaml", "version: 1.1.0", f"version: 1.1.{_LONG}"),
    ("releases/api.yaml", '">=2.0.0"', f'"{_LONG}"'),
    ("releases/api.yaml", "component: api\n", f"component: {_LONG}\n"),
    ("releases/api.yaml", "planned 2026-11-10T10", f"{'z' * 1000} 2026-11-10T10"),
    ("releases/api.yaml", "planned 2026-11-10T10:00:00+05:30", f"planned {'9' * 1000}"),
    ("releases/api.yaml", "planned 2026-11-10T10:00:00+05:30",
     f"replan 2026-11-10T10:00:00+05:30 {'9' * 1000} 2026-11-11"),
    ("calendar.yaml", "kind: freeze", f"kind: {_LONG}"),
]


@pytest.mark.parametrize(("name", "old", "new"), _BIG_ECHOES)
def test_a_problem_never_echoes_a_long_value(company_tree: Make, name: str, old: str,
                                             new: str) -> None:
    root = company_tree(replace={name: (old, new)})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert caught.value.problems
    assert all(len(str(p)) < 250 for p in caught.value.problems), [
        str(p)[:100] for p in caught.value.problems]


def test_a_window_name_is_not_echoed_whole(company_tree: Make) -> None:
    text = ("windows:\n"
            f"  - {{name: {_LONG}, kind: freeze, starts: 2026-12-19, ends: 2027-01-04}}\n"
            f"  - {{name: {_LONG}, kind: freeze, starts: 2026-12-19, ends: 2027-01-04}}\n")
    with pytest.raises(LoadError) as caught:
        read_company(company_tree(files={"calendar.yaml": text}))
    assert caught.value.problems
    assert all(len(str(p)) < 250 for p in caught.value.problems)


def test_a_wrongly_cased_name_gets_a_hint_but_still_fails(company_tree: Make) -> None:
    root = company_tree(replace={"releases/api.yaml": ("component: api\n", "component: API\n")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.file, p.field, p.message) for p in caught.value.problems] == [
        ("releases/api.yaml", "component",
         "no component named 'API' in the catalog (did you mean 'api'?)")]


def test_a_wrongly_cased_need_gets_a_hint(company_tree: Make) -> None:
    root = company_tree(replace={"releases/api.yaml": ("needs: {db-svc:", "needs: {DB-SVC:")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.field, p.message) for p in caught.value.problems] == [
        ("releases[1].needs.DB-SVC",
         "no component named 'DB-SVC' in the catalog (did you mean 'db-svc'?)")]


def test_a_failed_manifest_does_not_also_fail_its_jira_files(company_tree: Make) -> None:
    # One cause, one problem: api's two Jira versions and its item would each have said so too.
    root = company_tree(replace={"releases/api.yaml": ("component: api\n", "component: ghost\n")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.file, p.field, p.message) for p in caught.value.problems] == [
        ("releases/api.yaml", "component", "no component named 'ghost' in the catalog")]


def test_unknown_fields_are_refused_in_a_release_and_in_a_window(company_tree: Make) -> None:
    root = company_tree(replace={
        "releases/db-svc.yaml": ("  - version: 2.0.0\n", "  - version: 2.0.0\n    colour: blue\n"),
        "calendar.yaml": ("kind: freeze,", "kind: freeze, colour: blue,")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert sorted(_where(caught)) == [("calendar.yaml", "windows[0].colour"),
                                      ("releases/db-svc.yaml", "releases[0].colour")]


def test_the_company_becomes_the_graph_its_files_describe(company_tree: Make) -> None:
    g = to_graph(read_company(company_tree()))
    assert {name: c.owner for name, c in g.components.items()} == {
        "api": "team-a", "db-svc": "team-a"}
    assert {name: set(deps) for name, deps in g.depends_on.items()} == {
        "api": {"db-svc"}, "db-svc": set()}
    assert sorted((r.component, r.version, r.state, r.window) for r in g.releases) == [
        ("api", "1.0.0", "released", (date(2026, 10, 1), date(2026, 10, 1))),
        ("api", "1.1.0", "planned", (date(2026, 12, 1), date(2026, 12, 1))),
        ("db-svc", "2.0.0", "scoped", (date(2026, 11, 20), date(2026, 11, 20)))]
    assert [(n.component, n.spec) for r in g.releases for n in r.needs] == [("db-svc", ">=2.0.0")]
    assert g.windows == (
        Window("year-end freeze", "freeze", date(2026, 12, 19), date(2027, 1, 4)),)
    assert prod_version(g, "api") == "1.0.0"


def test_a_5000_character_jira_version_name_gives_a_short_message(company_tree: Make) -> None:
    root = company_tree(replace={"jira/versions.json": (
        '"name": "api 1.1.0"', '"name": "' + "x" * 5000 + '"')})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    named = [p for p in caught.value.problems if "names no release" in p.message]
    assert len(named) == 1 and len(named[0].message) < 200


# --- Second round of review fixes ---

API = "releases/api.yaml"
DB = "releases/db-svc.yaml"
HOSTILE_KEY = '"a\\e[2J\\u202eb"'  # YAML escapes: ESC, then U+202E, inside a double-quoted key
BAD_CHARS = {"Cc", "Cf"}


def _clean(text: str) -> bool:
    return not any(unicodedata.category(c) in BAD_CHARS for c in text)


def test_a_hostile_key_never_reaches_a_problem_field_raw(company_tree: Make) -> None:
    root = company_tree(
        replace={
            API: ("needs: {db-svc:", f"needs: {{{HOSTILE_KEY}:"),
            DB: ("  - version: 2.0.0\n", f"  - version: 2.0.0\n    {HOSTILE_KEY}: x\n"),
            "calendar.yaml": ("kind: freeze,", f"kind: freeze, {HOSTILE_KEY}: x,"),
        })
    with pytest.raises(LoadError) as caught:
        read_company(root)
    fields = [p.field for p in caught.value.problems]
    assert len(fields) >= 3
    assert all(_clean(f) for f in fields), fields
    assert all(_clean(p.message) for p in caught.value.problems)
    # Flattened, not quoted: the field stays readable.
    assert "releases[1].needs.a [2J b" in fields
    assert "releases[0].a [2J b" in fields
    assert "windows[0].a [2J b" in fields


def _calendar(*names: str) -> str:
    rows = "".join(f"  - {{name: {n}, kind: freeze, starts: 2026-12-19, ends: 2027-01-04}}\n"
                   for n in names)
    return "windows:\n" + rows


def test_window_names_are_flattened_before_the_duplicate_check(company_tree: Make) -> None:
    root = company_tree(files={"calendar.yaml": _calendar('"a\\tb"', "a b")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.field, p.message) for p in caught.value.problems] == [
        ("windows[1].name", "'a b' is defined twice")]


def test_a_window_name_of_only_invisible_characters_is_a_problem(company_tree: Make) -> None:
    root = company_tree(files={"calendar.yaml": _calendar('"\\t\\u200b"')})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.field, p.message) for p in caught.value.problems] == [
        ("windows[0]", "a window needs a name")]


def test_the_graph_gets_the_flattened_window_name(company_tree: Make) -> None:
    root = company_tree(files={"calendar.yaml": _calendar('"x\\ty"')})
    assert [w.name for w in read_company(root).windows] == ["x y"]


def test_a_jira_id_is_a_short_number(company_tree: Make) -> None:
    ugly = "7" * 1500 + "\x00" + "\x1b" + "8" * 1500
    versions = json.dumps([{"id": ugly, "name": "api 1.0.0"}])
    search = _search(_issue("API-1", ugly))
    root = company_tree(files={"jira/versions.json": versions, "jira/search.json": search})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert caught.value.problems
    assert all(len(str(p)) < 250 and _clean(str(p)) for p in caught.value.problems)


def test_a_5000_character_issue_key_gives_a_short_message(company_tree: Make) -> None:
    search = _search(_issue("A" * 5000, "2"))
    root = company_tree(files={"jira/search.json": search})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert caught.value.problems
    assert all(len(str(p)) < 250 for p in caught.value.problems)


def test_a_4400_digit_need_is_a_problem_not_a_later_crash(company_tree: Make) -> None:
    root = company_tree(replace={API: ('">=2.0.0"', '">=' + "9" * 4400 + '"')})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.field, p.message[:19]) for p in caught.value.problems] == [
        ("releases[1].needs.db-svc", "not a version range")]
    assert all(len(str(p)) < 250 for p in caught.value.problems)


def test_a_4400_digit_version_is_a_problem(company_tree: Make) -> None:
    root = company_tree(replace={API: ("version: 1.1.0", "version: 1.1." + "9" * 4400)})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert any(p.field == "releases[1].version" and "is not X.Y.Z" in p.message
               for p in caught.value.problems)


_API_RELEASED = "      - released 2026-10-01T11:00:00+05:30\n"
_DB_PLANNED = "      - planned 2026-11-01T10:00:00+05:30\n"
_DB_SCOPED = "      - scoped 2026-11-02T10:00:00+05:30\n"
_API_PLANNED_1_1 = "      - planned 2026-11-10T10:00:00+05:30\n"
_OTHER_API_1_0 = (
    "component: api\nreleases:\n  - version: 1.0.0\n    window: [2026-10-01, 2026-10-01]\n"
    "    events:\n      - planned 2026-09-01T10:00:00+05:30\n")
_WINDOW_1_1 = "window: [2026-12-01, 2026-12-01]"
_VERSION_3 = '{"id": "3", "name": "db-svc 2.0.0"'

# (replace, files, file, field, text): each edits the minimal company to break one rule, and the
# load must refuse it with that problem (SPEC-002-R5: the life-cycle rules).
RULES = [
    pytest.param({API: ("scoped 2026-09-02", "scoped 2026-09-01")}, None,
                 API, "releases[0].events[1]", "is not later than", id="event-at-the-same-time"),
    pytest.param({API: ("scoped 2026-09-02", "scoped 2026-08-01")}, None,
                 API, "releases[0].events[1]", "is not later than", id="event-earlier"),
    pytest.param({API: ("ready 2026-09-03T10:00:00+05:30", "ready 2026-09-03T10:00:00")}, None,
                 API, "releases[0].events[2]", "needs its UTC offset", id="naive-time"),
    pytest.param({API: ("ready 2026-09-03", "soon 2026-09-03")}, None,
                 API, "releases[0].events[2]", "unknown state 'soon'", id="unknown-state"),
    pytest.param({DB: (_DB_PLANNED, "")}, None,
                 DB, "releases[0].events[0]", "a release must start with planned",
                 id="first-event-not-planned"),
    pytest.param({DB: ("scoped 2026-11-02", "ready 2026-11-02")}, None,
                 DB, "releases[0].events[1]", "planned cannot move to ready", id="skipped-state"),
    pytest.param({API: (_API_RELEASED,
                        "      - rolled_back 2026-10-01T11:00:00+05:30\n"
                        "      - scoped 2026-10-02T10:00:00+05:30\n")}, None,
                 API, "releases[0].events[7]", "rolled_back cannot move to scoped",
                 id="event-after-rolled-back"),
    pytest.param({API: (_API_RELEASED,
                        _API_RELEASED
                        + "      - replan 2026-10-02T10:00:00+05:30 2026-10-05 2026-10-05\n")},
                 None, API, "releases[0].events[7]", "a replan needs a release in flight",
                 id="replan-after-released"),
    pytest.param({DB: (_DB_PLANNED,
                       "      - replan 2026-11-01T10:00:00+05:30 2026-11-20 2026-11-21\n"
                       "      - planned 2026-11-01T11:00:00+05:30\n")}, None,
                 DB, "releases[0].events[0]", "a replan needs a release in flight",
                 id="replan-before-planned"),
    pytest.param({DB: (_DB_SCOPED,
                       _DB_SCOPED
                       + "      - replan 2026-11-05T10:00:00+05:30 2026-11-25 2026-11-24\n")},
                 None, DB, "releases[0].events[2]", "the window ends before it starts",
                 id="replan-window-reversed"),
    pytest.param({DB: ("window: [2026-11-20, 2026-11-20]", "window: [2026-11-21, 2026-11-20]")},
                 None, DB, "releases[0].window", "ends before it starts",
                 id="release-window-reversed"),
    pytest.param({API: ("needs: {db-svc:", "needs: {api:")}, None,
                 API, "releases[1].needs.api", "its own component", id="need-on-itself"),
    pytest.param({API: ("needs: {db-svc:", "needs: {ghost:")}, None,
                 API, "releases[1].needs.ghost", "no component named 'ghost'",
                 id="need-on-a-ghost"),
    pytest.param({DB: ("version: 2.0.0", "version: 2.0")}, None,
                 DB, "releases[0].version", "is not X.Y.Z", id="version-without-a-patch"),
    pytest.param(None, {"releases/zzz.yaml": _OTHER_API_1_0},
                 "releases/zzz.yaml", "releases[0].version", "api 1.0.0 is defined twice",
                 id="release-defined-in-two-files"),
    pytest.param({"calendar.yaml": ("ends: 2027-01-04", "ends: 2026-12-01")}, None,
                 "calendar.yaml", "windows[0]", "ends before it starts", id="window-reversed"),
    pytest.param({API: (_API_PLANNED_1_1, "      - planned 2026-11-10 10:00:00+05:30\n")}, None,
                 API, "releases[1].events[0]", "such as 'planned 2026-11-10T10:00:00+05:30'",
                 id="time-with-a-space"),
    pytest.param({API: (_API_PLANNED_1_1,
                        '      - "planned 2026-11-10T10:00:00+05:30\\n"\n')}, None,
                 API, "releases[1].events[0]", "expected '<state> <time>'",
                 id="trailing-newline"),
    pytest.param({"jira/versions.json": (_VERSION_3, '{"id": "3", "name": "api 1.1.0"')}, None,
                 "jira/versions.json", "[2]", "Jira version 'api 1.1.0' is listed twice",
                 id="jira-name-twice"),
    pytest.param({"jira/versions.json": (_VERSION_3, '{"id": "2", "name": "db-svc 2.0.0"')}, None,
                 "jira/versions.json", "[2]", "Jira id '2' is used twice", id="jira-id-twice"),
    pytest.param({API: (_WINDOW_1_1, "window: [0, 86400]")}, None,
                 API, "releases[1].window", "date", id="window-of-integers"),
    pytest.param({API: (_WINDOW_1_1, "window: ['2026-12-01', 2026-12-01]")}, None,
                 API, "releases[1].window", "date", id="window-of-a-string"),
    pytest.param({API: (_WINDOW_1_1, "window: [1999-12-01, 1999-12-01]")}, None,
                 API, "releases[1].window", "year out of range", id="window-year-too-early"),
    pytest.param({"calendar.yaml": ("ends: 2027-01-04", "ends: 2101-01-04")}, None,
                 "calendar.yaml", "windows[0]", "year out of range", id="calendar-year-too-late"),
    pytest.param({API: (_API_PLANNED_1_1, "      - planned 0001-01-01T00:00:00+14:00\n")}, None,
                 API, "releases[1].events[0]", "year out of range", id="event-in-year-1"),
]


@pytest.mark.parametrize(("replace", "files", "file", "field", "text"), RULES)
def test_the_release_rules_refuse_what_they_should(
        company_tree: Make, replace: dict[str, tuple[str, str]] | None,
        files: dict[str, str | None] | None, file: str, field: str, text: str) -> None:
    root = company_tree(replace=replace, files=files)
    with pytest.raises(LoadError) as caught:
        read_company(root)
    found = [(p.file, p.field, p.message) for p in caught.value.problems]
    assert any(f == file and field in fld and text in m for f, fld, m in found), found


CATALOG_SKIPPED = ("releases/", "(folder)", "manifest names were not checked against the "
                   "catalog: fix the catalog's problems first")
VERSIONS_SKIPPED = ("jira/search.json", "(file)", "fixVersion ids were not checked against "
                    "jira/versions.json: fix its problems first")


def _found(caught: pytest.ExceptionInfo[LoadError]) -> list[tuple[str, str, str]]:
    return [(p.file, p.field, p.message) for p in caught.value.problems]


def test_a_broken_catalog_is_the_cause_and_one_summary_says_names_were_not_checked(
        company_tree: Make) -> None:
    root = company_tree(replace={"catalog/team.yaml": (
        "type: service, lifecycle: production, owner: team-a}",
        "type: 'not ok!', lifecycle: production, owner: team-a}")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    found = _found(caught)
    assert {file for file, _, _ in found} == {"catalog/team.yaml", "releases/"}
    assert found.count(CATALOG_SKIPPED) == 1  # one summary, however many names were skipped
    assert not any("no component named" in message for _, _, message in found)


def test_a_bad_versions_file_is_the_cause_and_one_summary_says_ids_were_not_checked(
        company_tree: Make) -> None:
    root = company_tree(replace={"jira/versions.json": ('{"id": "2", "name": "api 1.1.0"',
                                                        '{"id": "2"')})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert _found(caught) == [
        ("jira/versions.json", "[1].name", "Field required"), VERSIONS_SKIPPED]


def test_a_clean_company_and_unrelated_problems_carry_neither_summary(company_tree: Make) -> None:
    assert read_company(company_tree()).releases  # nothing was skipped, so nothing is said
    # A problem in the calendar skips no check: only that one problem is listed.
    root = company_tree(replace={"calendar.yaml": ("ends: 2027-01-04", "ends: 2026-12-01")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(f, fld) for f, fld, _ in _found(caught)] == [("calendar.yaml", "windows[0]")]
    # Nor does a catalog problem that leaves every manifest name known (an unknown owner).
    root = company_tree(replace={
        "catalog/team.yaml": ("owner: group:team-a", "owner: group:nobody")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(f, fld) for f, fld, _ in _found(caught)] == [
        ("catalog/team.yaml", "documents[1].spec.owner")]
    # Nor does a versions problem that leaves every issue's id known (a name with no release).
    root = company_tree(replace={"jira/versions.json": ('"name": "db-svc 2.0.0"',
                                                        '"name": "db-svc 9.9.9"')})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(f, fld) for f, fld, _ in _found(caught)] == [("jira/versions.json", "[2].name")]


def test_an_unrelated_bad_owner_and_a_ghost_need_report_the_owner_and_the_summary(
        company_tree: Make) -> None:
    root = company_tree(replace={
        "catalog/team.yaml": ("owner: group:team-a", "owner: group:nobody"),
        API: ("needs: {db-svc:", "needs: {ghost:")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(f, fld) for f, fld, _ in _found(caught)] == [
        ("catalog/team.yaml", "documents[1].spec.owner"), CATALOG_SKIPPED[:2]]


def test_the_summaries_come_with_each_cause_when_both_files_are_broken(company_tree: Make) -> None:
    root = company_tree(replace={
        "catalog/team.yaml": ("owner: group:team-a", "owner: group:nobody"),
        API: ("needs: {db-svc:", "needs: {ghost:"),
        "jira/versions.json": ('{"id": "2", "name": "api 1.1.0"', '{"id": "2"')})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    found = _found(caught)
    assert CATALOG_SKIPPED in found and VERSIONS_SKIPPED in found
    assert len(found) == 4


@pytest.mark.parametrize(("name", "old", "new", "field"), [
    ("releases/api.yaml", "window: [2026-12-01, 2026-12-01]",
     "window: ['2026-12-01', 2026-12-01]", "releases[1].window[0]"),
    ("calendar.yaml", "starts: 2026-12-19", "starts: '2026-12-19'", "windows[0].starts"),
])
def test_a_quoted_date_says_to_write_it_unquoted(company_tree: Make, name: str, old: str,
                                                 new: str, field: str) -> None:
    with pytest.raises(LoadError) as caught:
        read_company(company_tree(replace={name: (old, new)}))
    assert _found(caught) == [(name, field, "Input should be a valid date "
                               "(write the date unquoted, as YYYY-MM-DD)")]


def test_a_repeated_key_in_a_manifest_or_a_jira_file_is_a_problem(company_tree: Make) -> None:
    root = company_tree(
        replace={API: ('needs: {db-svc: ">=2.0.0"}',
                       'needs: {db-svc: ">=2.0.0", db-svc: ">=9.0.0"}')},
        files={"jira/search.json": '{"issues": [], "issues": []}\n'})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    found = {(p.file, p.field): p.message for p in caught.value.problems}
    assert found[(API, "(file)")].startswith("duplicate key 'db-svc' at line ")
    assert found[("jira/search.json", "(file)")] == "duplicate key 'issues'"


def test_a_doubled_releases_key_is_a_problem(company_tree: Make) -> None:
    root = company_tree(replace={DB: ("releases:\n", "releases: []\nreleases:\n")})
    with pytest.raises(LoadError) as caught:
        read_company(root)
    assert [(p.file, p.field, p.message) for p in caught.value.problems] == [
        (DB, "(file)", "duplicate key 'releases' at line 3")]


def test_a_yaml_merge_key_in_a_manifest_still_loads(company_tree: Make) -> None:
    text = ("component: db-svc\n"
            "releases:\n"
            "  - &base\n"
            "    version: 2.0.0\n"
            "    window: [2026-11-20, 2026-11-20]\n"
            "    events: [planned 2026-11-01T10:00:00+05:30]\n"
            "  - <<: *base\n"
            "    version: 2.1.0\n")
    root = company_tree(files={DB: text, "jira/versions.json": "[]\n",
                               "jira/search.json": '{"issues": []}\n'})
    labels = sorted(f"{r.component} {r.version}" for r in read_company(root).releases)
    assert "db-svc 2.1.0" in labels


@pytest.mark.parametrize("spelling", ['">=2.0.0,<3"', '"<3,>=2.0.0"', '"< 3 , >= 2.0.0"'])
def test_a_range_is_stored_in_one_spelling(company_tree: Make, spelling: str) -> None:
    root = company_tree(replace={API: ('">=2.0.0"', spelling)})
    releases = {(r.component, r.version): r for r in read_company(root).releases}
    api = releases[("api", "1.1.0")]
    assert api.needs == (("db-svc", "<3,>=2.0.0"),)
