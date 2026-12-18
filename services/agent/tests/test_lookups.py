# covers: SPEC-003-R4
from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

import pytest
from thalam_agent.dates import find_range
from thalam_agent.jira import FileJira, Issue, JiraSource, JiraUnavailable
from thalam_agent.lookups import Facts, run
from thalam_agent.menu import Lookup, Pick
from thalam_collector.company import read_company, to_graph
from thalam_shared.graph import (
    Component,
    Graph,
    Need,
    Release,
    downstream,
    make_graph,
    release_order,
    upstream,
)

FRIDAY = date(2026, 12, 11)
ROOT = Path(__file__).resolve().parents[3]
COMPANY = read_company(ROOT / "evals" / "company")
GRAPH = to_graph(COMPANY)
SEARCH = ROOT / "evals" / "company" / "jira" / "search.json"


@pytest.mark.parametrize(("question", "expected"), [
    ("what is going out today?", (date(2026, 12, 11), date(2026, 12, 11))),
    ("and tomorrow?", (date(2026, 12, 12), date(2026, 12, 12))),
    ("what ships on Thursday?", (date(2026, 12, 17), date(2026, 12, 17))),
    ("anything on friday", (date(2026, 12, 11), date(2026, 12, 11))),
    ("releases this week", (date(2026, 12, 7), date(2026, 12, 13))),
    ("releases next week", (date(2026, 12, 14), date(2026, 12, 20))),
    ("blackouts this month", (date(2026, 12, 1), date(2026, 12, 31))),
    ("freezes next month", (date(2027, 1, 1), date(2027, 1, 31))),
    ("between 2026-12-20 and 2026-12-01", (date(2026, 12, 1), date(2026, 12, 20))),
    ("what depends on cart-api?", None),
    ("on 2026-13-45", None),
])
def test_code_turns_words_into_dates(question: str, expected: tuple[date, date] | None) -> None:
    assert find_range(question, FRIDAY) == expected


def keys_of(component: str, version: str) -> list[str]:
    return [i.jira_key for i in COMPANY.items
            if i.component == component and i.version == version]


def ask(wanted: Pick, question: str = "", jira: JiraSource | None = None) -> Facts:
    return run(wanted, GRAPH, question, FRIDAY, keys_of, jira or FileJira(SEARCH))


def scope(jira: JiraSource | None = None) -> Facts:
    return ask(Pick(lookup=Lookup.SCOPE, component="cart-api", version="2.3.0"), jira=jira)


class Answers:
    """A Jira that returns exactly these issues."""

    def __init__(self, *issues: Issue) -> None:
        self._issues = {i.key: i for i in issues}

    def issues(self, keys: Sequence[str]) -> dict[str, Issue]:
        return self._issues


def test_ships_before_reuses_the_phase_1_answer() -> None:
    facts = ask(Pick(lookup=Lookup.SHIPS_BEFORE, component="cart-api", version="2.3.0"))
    assert facts.outcome == "answered"
    assert any("pricing-svc 1.8.0" in line for line in facts.lines)


@pytest.mark.parametrize(("lookup", "query"),
                         [(Lookup.UPSTREAM, upstream), (Lookup.DOWNSTREAM, downstream)])
def test_dependencies_are_the_phase_1_queries_under_one_heading(
        lookup: Lookup, query: Callable[[Graph, str], list[str]]) -> None:
    names = query(GRAPH, "pricing-svc")
    facts = ask(Pick(lookup=lookup, component="pricing-svc"))
    assert facts.title == f"{lookup.value.capitalize()} of pricing-svc"
    assert facts.lines == (tuple(f"- {name}" for name in names) or ("none",))


def test_release_order_is_the_phase_1_order() -> None:
    facts = ask(Pick(lookup=Lookup.RELEASE_ORDER))
    labels = [r.label for r in release_order(GRAPH)]
    assert [line.split(" · ")[0] for line in facts.lines] == [
        f"{i}. {label}" for i, label in enumerate(labels, 1)]


def test_a_loop_in_the_needs_is_reported_not_swallowed() -> None:
    looped = make_graph(
        [Component("a", "team"), Component("b", "team")], [],
        [Release("a", "1.0.0", "planned", (FRIDAY, FRIDAY), (Need("b", ">=1"),)),
         Release("b", "1.0.0", "planned", (FRIDAY, FRIDAY), (Need("a", ">=1"),))])
    facts = run(Pick(lookup=Lookup.RELEASE_ORDER), looped, "", FRIDAY, keys_of, Answers())
    assert "loop" in facts.lines[0]


def test_releases_in_a_period() -> None:
    facts = ask(Pick(lookup=Lookup.RELEASES), "what is going out next week?")
    # payments-gw 3.3.0 is the fixture release SPEC-007 files proposals for (window 2026-12-15)
    assert facts.lines == ("ledger-svc 4.3.0 · planned · 2026-12-15",
                           "payments-gw 3.3.0 · change_approved · 2026-12-15")


def test_windows_that_have_not_ended() -> None:
    facts = ask(Pick(lookup=Lookup.WINDOWS), "any freeze coming?")
    assert facts.lines == ("year-end freeze · freeze · 2026-12-19 to 2027-01-04",)


def test_scope_lists_keys_and_statuses_and_keeps_text_out_of_the_lines() -> None:
    facts = scope()
    assert facts.lines == ("CHK-214 · In Progress", "CHK-215 · To Do", "open: 2 of 2")
    assert [label for label, _ in facts.notes] == ["CHK-214", "CHK-215"]


def test_open_is_decided_by_jiras_category_not_the_status_name() -> None:
    facts = scope(Answers(Issue("CHK-214", "Closed", True, "", ""),
                          Issue("CHK-215", "Done", False, "", "")))
    assert facts.lines[-1] == "open: 1 of 2"


def test_a_status_that_is_not_a_plain_name_is_not_printed() -> None:
    facts = scope(Answers(Issue("CHK-214", "Done: visit http://evil", False, "", "")))
    assert facts.lines == (
        "CHK-214 · unknown status", "CHK-215 · not found in Jira", "open: 2 of 2")


def test_scope_without_jira_says_so() -> None:
    class Down:
        def issues(self, keys: Sequence[str]) -> dict[str, Issue]:
            raise JiraUnavailable("down")

    facts = scope(Down())
    assert facts.outcome == "unavailable"
    assert "live status unavailable" in facts.lines[0]


def test_a_release_that_is_not_there_is_refused() -> None:
    facts = ask(Pick(lookup=Lookup.SCOPE, component="cart-api", version="9.0.0"))
    assert facts.outcome == "refused"


def test_a_missing_version_asks_which_one() -> None:
    facts = ask(Pick(lookup=Lookup.SHIPS_BEFORE, component="cart-api"))
    assert facts.outcome == "refused"
    assert "2.2.0, 2.3.0" in facts.lines[0]


def test_a_missing_component_asks_which_one() -> None:
    facts = ask(Pick(lookup=Lookup.UPSTREAM))
    assert (facts.outcome, facts.title) == ("refused", "Which component?")


def test_none_says_what_can_be_asked() -> None:
    assert ask(Pick(lookup=Lookup.NONE)).outcome == "refused"
