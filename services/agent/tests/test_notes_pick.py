"""Picking the two notes lookups: a read may lean on the conversation, as for the others
(SPEC-010-R14)."""
# covers: SPEC-010-R14

from __future__ import annotations

import json

from thalam_agent.fakes import FakeModel
from thalam_agent.menu import Lookup, Pick
from thalam_agent.pick import Turn, pick

COMPONENTS = ["cart-api", "payments-gw"]


def reply(lookup: str, component: str = "", version: str = "") -> str:
    return json.dumps({"lookup": lookup, "component": component, "version": version})


def test_a_notes_question_picks_the_lookup_with_the_release() -> None:
    model = FakeModel([reply("notes", "payments-gw", "3.2.1")])
    found = pick(model, "show the release notes for payments-gw 3.2.1", [], COMPONENTS)
    assert found == Pick(lookup=Lookup.NOTES, component="payments-gw", version="3.2.1")


def test_a_notes_question_may_use_the_earlier_turn_for_the_release() -> None:
    history = [Turn(question="is payments-gw 3.2.1 ready?", lookup="readiness",
                    component="payments-gw", version="3.2.1")]
    model = FakeModel([reply("notes", "payments-gw", "")])
    found = pick(model, "and the customer notes?", history, COMPONENTS)
    assert (found.component, found.version) == ("payments-gw", "3.2.1")


def test_a_calendar_question_needs_no_release() -> None:
    model = FakeModel([reply("calendar", "payments-gw", "3.2.1")])
    found = pick(model, "what is going out this week?", [], COMPONENTS)
    assert found == Pick(lookup=Lookup.CALENDAR)
