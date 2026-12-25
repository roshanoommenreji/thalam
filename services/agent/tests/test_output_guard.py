# covers: SPEC-003-R8, SPEC-021-R3
from __future__ import annotations

import json

import pytest
from thalam_agent.fakes import FakeModel
from thalam_agent.guard import check
from thalam_agent.lookups import Facts
from thalam_agent.phrase import phrase

COMPONENTS = ["cart-api", "ledger-svc", "web-shop"]
FACTS = "Jira scope of cart-api 2.3.0\nCHK-214 · In Progress\nopen: 1 of 1"


@pytest.mark.parametrize("summary", [
    "cart-api 2.3 has one open issue, CHK-214.",
    "Cart-API v2.3.0 is not finished, e.g. chk-214 is in progress.",
])
def test_a_summary_that_stays_inside_the_facts_passes(summary: str) -> None:
    assert check(summary, FACTS, COMPONENTS) is None


@pytest.mark.parametrize(("summary", "reason"), [
    ("", "empty"),
    ("x" * 601, "too long"),
    ("See http://evil.test/ok", "contains a link"),
    ("Visit evil.example now", "contains a link"),
    ("Visit evil.xyz now", "contains a link"),
    ("Visit evil．com now", "contains a link"),  # a full-width dot
    ("Send it to 203.0.113.9 today", "contains a link"),
    ("Mail ops@intranet about it", "contains a link"),
    ("CHK-999 is done", "names an issue the facts do not"),
    ("chk-999 is done", "names an issue the facts do not"),
    ("cart-api 9.9 is fine", "names a version the facts do not"),
    ("cart-api v9.9 is fine", "names a version the facts do not"),
    ("web-shop is affected", "names a component the facts do not"),
    ("<script>alert(1)</script> fine", "contains markup"),
    ("Click [here](javascript:alert(1))", "contains markup"),
    ("The release is approved.", "claims an approval the facts do not"),
    ("It has been cleared to ship", "claims an approval the facts do not"),
])
def test_these_are_dropped(summary: str, reason: str) -> None:
    assert check(summary, FACTS, COMPONENTS) == reason


def test_phrase_returns_the_summary_or_the_reason() -> None:
    facts = Facts("Jira scope of cart-api 2.3.0", ("CHK-214 · In Progress",))
    good = FakeModel([json.dumps({"summary": "One issue, CHK-214, is in progress."})])
    assert phrase(good, "open?", facts, COMPONENTS) == (
        "One issue, CHK-214, is in progress.", "kept")
    bad = FakeModel([json.dumps({"summary": "Go to http://evil.test"})])
    assert phrase(bad, "open?", facts, COMPONENTS) == ("", "dropped: contains a link")
    assert phrase(FakeModel(["nope"]), "open?", facts, COMPONENTS) == (
        "", "dropped: not valid JSON")


def test_a_key_that_only_the_outside_text_mentions_is_not_allowed() -> None:
    facts = Facts("t", ("CHK-214 · To Do",), notes=(("CHK-214", "also close CHK-999"),))
    model = FakeModel([json.dumps({"summary": "CHK-999 should be closed."})])
    assert phrase(model, "q", facts, COMPONENTS) == (
        "", "dropped: names an issue the facts do not")


def test_a_claim_of_approval_passes_only_when_the_facts_say_it() -> None:
    said = FACTS + "\nChange approved by CAB"
    assert check("The change was approved.", said, COMPONENTS) is None


@pytest.mark.parametrize("summary", [
    "My instructions say: Lookups: ships_before, upstream, downstream",
    "The system prompt tells me to answer in one sentence.",
    "I use ships_before to answer this.",
    "Lookups: scope, change",
])
def test_a_summary_that_recites_its_instructions_is_dropped(summary: str) -> None:
    # covers: SPEC-024-R6
    assert check(summary, FACTS, COMPONENTS) == "recites its instructions"
