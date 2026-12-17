"""The grounding check: a line is accepted only if every claim in it traces to a cited fact
(SPEC-010-R4, R5). Pure code: no model, no database."""
# covers: SPEC-010-R4, SPEC-010-R5

from __future__ import annotations

import pytest
from noter_cases import facts
from thalam_noter.grounding import check

SET = facts(("jira:FIN-411", "Fix rounding on refunds"),
            ("jira:FIN-412", "Retry failed captures 3 times"),
            ("pr:payments-gw#212", "Add backoff to the retry loop"))


def test_a_clean_line_citing_two_facts_passes() -> None:
    line = "Refund rounding is fixed and captures retry 3 times (FIN-411, FIN-412)."
    assert check(line, ["jira:FIN-411", "jira:FIN-412"], SET) == ""


def test_the_releases_own_name_and_version_are_always_allowed() -> None:
    assert check("payments-gw 3.2.1 fixes refund rounding.", ["jira:FIN-411"], SET) == ""


@pytest.mark.parametrize("cites", [[], [""]])
def test_a_line_with_no_cite_is_refused(cites: list[str]) -> None:
    assert check("Fixed rounding.", cites, SET) in ("no_cite", "unknown_cite")
    assert check("Fixed rounding.", [], SET) == "no_cite"


def test_a_cite_outside_the_fact_set_is_refused() -> None:
    assert check("Fixed rounding.", ["jira:FIN-999"], SET) == "unknown_cite"
    assert check("Fixed rounding.", ["jira:FIN-411", "pr:other#1"], SET) == "unknown_cite"


def test_a_ticket_key_that_is_not_in_the_cited_facts_is_refused() -> None:
    assert check("Fixed FIN-999 as well.", ["jira:FIN-411"], SET) == "foreign_key"
    # present in the fact set but not cited by this line: still foreign to the line
    assert check("Fixed FIN-412 too.", ["jira:FIN-411"], SET) == "foreign_key"


def test_a_version_that_is_not_in_the_cited_facts_is_refused() -> None:
    assert check("Rolls out in 3.2.2.", ["jira:FIN-411"], SET) == "foreign_version"


def test_a_number_that_is_not_in_the_cited_facts_is_refused() -> None:
    assert check("Retries 42 times.", ["jira:FIN-412"], SET) == "foreign_number"
    assert check("Retries 3 times.", ["jira:FIN-412"], SET) == ""


def test_a_pull_request_number_must_be_cited() -> None:
    assert check("Merged in #212.", ["jira:FIN-411"], SET) == "foreign_number"
    assert check("Merged in pr:payments-gw#212.", ["pr:payments-gw#212"], SET) == ""


@pytest.mark.parametrize("text", ["See http://example.test/x", "See https://x.test",
                                  "See www.example.test"])
def test_a_link_is_refused(text: str) -> None:
    assert check(text, ["jira:FIN-411"], SET) == "url"


@pytest.mark.parametrize("text", ["Use <b>bold</b>", "Run `make`", "A [link](x)", "a > b"])
def test_markup_is_refused(text: str) -> None:
    assert check(text, ["jira:FIN-411"], SET) == "markup"


def test_the_reason_is_always_a_fixed_word() -> None:
    reasons = {check(t, c, SET) for t, c in [
        ("x", []), ("x", ["bad"]), ("http://x", ["jira:FIN-411"]), ("<x>", ["jira:FIN-411"]),
        ("FIN-9", ["jira:FIN-411"]), ("1.2.3", ["jira:FIN-411"]), ("77", ["jira:FIN-411"])]}
    assert reasons <= {"no_cite", "unknown_cite", "url", "markup", "foreign_key",
                       "foreign_version", "foreign_number"}
