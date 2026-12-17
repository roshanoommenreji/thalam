"""One draft, three renderings (SPEC-010-R7, R8)."""
# covers: SPEC-010-R7, SPEC-010-R8

from __future__ import annotations

import json
import re

import pytest
from noter_cases import facts
from thalam_agent.fakes import FakeModel
from thalam_noter.audiences import AUDIENCES, render, strip_internal
from thalam_noter.draft import draft
from thalam_noter.model import Readiness

SET = facts(("jira:FIN-411", "Fix rounding on refunds"),
            ("jira:FIN-412", "Retry failed captures"),
            ("pr:payments-gw#212", "Add backoff to the retry loop"),
            ("pr:payments-gw#215", "Upgrade the ledger client"),
            internal=("pr:payments-gw#215",))
REPLY = json.dumps({"lines": [
    {"text": "Refund rounding is fixed (FIN-411).", "cites": ["jira:FIN-411"]},
    {"text": "Failed captures are retried with backoff (FIN-412, pr:payments-gw#212).",
     "cites": ["jira:FIN-412", "pr:payments-gw#212"]},
    {"text": "The ledger client was upgraded in payments-gw.", "cites": ["pr:payments-gw#215"]}]})


@pytest.fixture
def made():  # type: ignore[no-untyped-def]
    return draft(FakeModel([REPLY]), SET)


def test_engineering_lists_every_line_as_drafted(made) -> None:  # type: ignore[no-untyped-def]
    got = render("engineering", made, SET, None)
    assert [line.text for line in got] == [line.text for line in made.lines]
    assert any("FIN-411" in line.text for line in got)


def test_customer_has_no_internal_fact_key_pull_request_or_component(made) -> None:  # type: ignore[no-untyped-def]
    got = render("customer", made, SET, None)
    assert got, "the customer notes are not empty"
    joined = " ".join(line.text for line in got)
    assert not re.search(r"FIN-\d+|#\d+|pr:|jira:|payments-gw", joined)
    assert "ledger" not in joined.lower()  # the internal pull request's line is left out
    assert all(line.cites for line in got)
    assert not any("pr:payments-gw#215" in line.cites for line in got)


def test_customer_uses_the_title_for_a_template_line() -> None:
    from thalam_agent.fakes import FakeModel as Fake
    template_only = draft(Fake(["not json"]), SET)
    got = render("customer", template_only, SET, None)
    assert "Fix rounding on refunds" in [line.text for line in got]
    assert all(line.fallback for line in got)


def test_a_customer_line_that_loses_its_meaning_is_dropped() -> None:
    assert strip_internal("FIN-411 (pr:payments-gw#212)", "payments-gw") == ""
    assert strip_internal("Fixed rounding (FIN-411).", "payments-gw") == "Fixed rounding."


def test_all_three_audiences_come_from_one_draft(made) -> None:  # type: ignore[no-untyped-def]
    ready = Readiness(198, "no-go", 12, "CHG0030008", ("scope_done",))
    for audience in AUDIENCES:
        assert render(audience, made, SET, ready)


def test_the_cab_summary_cites_the_run_and_the_change(made) -> None:  # type: ignore[no-untyped-def]
    ready = Readiness(198, "no-go", 12, "CHG0030008", ("scope_done",))
    got = render("cab", made, SET, ready)
    assert got[0].cites == ("check:198",)
    assert "198" in got[0].text and "no-go" in got[0].text and "scope_done" in got[0].text
    assert got[1].text == "Change CHG0030008." and got[1].cites == ("check:198",)


def test_the_cab_summary_lists_open_items_with_their_ids() -> None:
    open_set = facts(("jira:FIN-411", "Fix rounding"), ("jira:FIN-412", "Add a retry"))
    open_set = type(open_set)(open_set.release, tuple(
        f if f.id != "jira:FIN-412" else type(f)(f.id, f.kind, f.title, "open", f.internal)
        for f in open_set.facts), "live", "seeded")
    got = render("cab", draft(FakeModel(["not json"]), open_set), open_set, None)
    assert any(line.text.startswith("Still open: jira:FIN-412") for line in got)


def test_the_cab_summary_says_so_when_there_is_no_run(made) -> None:  # type: ignore[no-untyped-def]
    got = render("cab", made, SET, None)
    assert got[0].text == "No readiness run on file for this release."
    assert got[0].cites == ("check:none",)


def test_a_run_with_no_failures_or_change_says_only_the_verdict(made) -> None:  # type: ignore[no-untyped-def]
    got = render("cab", made, SET, Readiness(7, "go", 3, "", ()))
    assert got[0].text == "Readiness run 7, 3 minutes old: go."
    assert not got[1].text.startswith("Change")


def test_an_unknown_audience_is_refused(made) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError):
        render("press", made, SET, None)


def test_customer_notes_leave_out_anything_that_has_not_shipped() -> None:
    """A line that cites a still-open issue is for engineers and the CAB, never for customers."""
    base = facts(("jira:FIN-411", "Fix rounding on refunds"), ("jira:FIN-412", "Retry captures"))
    open_set = type(base)(base.release, tuple(
        f if f.id != "jira:FIN-412" else type(f)(f.id, f.kind, f.title, "open", f.internal)
        for f in base.facts), "live", "seeded")
    made = draft(FakeModel(["not json"]), open_set)
    texts = [line.text for line in render("customer", made, open_set, None)]
    assert texts == ["Fix rounding on refunds"]
    engineering = render("engineering", made, open_set, None)
    assert any("Retry captures" in line.text for line in engineering)
