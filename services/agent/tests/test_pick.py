# covers: SPEC-003-R2, SPEC-003-R3
from __future__ import annotations

import json

import pytest
from thalam_agent.fakes import FakeModel
from thalam_agent.menu import Lookup, Pick
from thalam_agent.pick import Turn, pick

COMPONENTS = ["cart-api", "ledger-svc"]


def reply(lookup: str, component: str = "", version: str = "") -> str:
    return json.dumps({"lookup": lookup, "component": component, "version": version})


def earlier() -> list[Turn]:
    return [Turn(question="what ships before cart-api 2.3?", lookup="ships_before",
                 component="cart-api", version="2.3.0")]


def test_a_good_pick_is_returned_with_a_full_version() -> None:
    model = FakeModel([reply("ships_before", "cart-api", "2.3")])
    found = pick(model, "what ships before cart-api 2.3?", [], COMPONENTS)
    assert found == Pick(lookup=Lookup.SHIPS_BEFORE, component="cart-api", version="2.3.0")


@pytest.mark.parametrize("bad", [
    "not json",
    reply("delete_everything"),
    reply("upstream", "evil-svc"),
    '{"lookup": "upstream", "component": "cart-api", "version": "", "sql": "x"}',
])
def test_bad_output_is_retried_once_then_refused(bad: str) -> None:
    model = FakeModel([bad, bad])
    assert pick(model, "anything", [], COMPONENTS).lookup is Lookup.NONE
    assert len(model.calls) == 2


def test_the_version_in_the_question_beats_the_models() -> None:
    model = FakeModel([reply("scope", "cart-api", "9.9.9")])
    assert pick(model, "what is in cart-api 2.3?", [], COMPONENTS).version == "2.3.0"


@pytest.mark.parametrize("typed", ["v2.3", "V2.3.0", "(2.3)"])
def test_a_version_is_read_the_ways_people_type_it(typed: str) -> None:
    model = FakeModel([reply("scope", "cart-api")])
    assert pick(model, f"what is in cart-api {typed}?", [], COMPONENTS).version == "2.3.0"


def test_a_version_nobody_typed_is_dropped() -> None:
    model = FakeModel([reply("scope", "cart-api", "9.9.9")])
    assert pick(model, "what is in cart-api?", [], COMPONENTS).version == ""


def test_a_follow_up_takes_the_release_from_the_thread() -> None:
    model = FakeModel([reply("scope")])
    found = pick(model, "what is still open in it?", earlier(), COMPONENTS)
    assert (found.component, found.version) == ("cart-api", "2.3.0")


def test_a_lookup_without_arguments_drops_them() -> None:
    model = FakeModel([reply("release_order", "cart-api", "2.3")])
    assert pick(model, "safe order?", [], COMPONENTS) == Pick(lookup=Lookup.RELEASE_ORDER)


def test_the_prompt_holds_names_earlier_questions_and_picks() -> None:
    model = FakeModel([reply("upstream", "cart-api")])
    pick(model, "what does it depend on?", earlier(), COMPONENTS)
    system, user = model.calls[0]
    assert "ships_before" in system
    assert "cart-api, ledger-svc" in user
    assert "what ships before cart-api 2.3?" in user
    assert "what does it depend on?" in user
