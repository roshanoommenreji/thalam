"""Picking the two readiness lookups: a proposal needs the release spelled out in the question,
a read may lean on the conversation, as for the others (SPEC-009-R11)."""
# covers: SPEC-009-R11

from __future__ import annotations

import json

from thalam_agent.fakes import FakeModel
from thalam_agent.menu import Lookup, Pick
from thalam_agent.pick import Turn, pick

COMPONENTS = ["cart-api", "payments-gw"]


def reply(lookup: str, component: str = "", version: str = "") -> str:
    return json.dumps({"lookup": lookup, "component": component, "version": version})


def test_a_readiness_question_picks_the_lookup_with_the_release() -> None:
    model = FakeModel([reply("readiness", "payments-gw", "3.3")])
    found = pick(model, "is payments-gw 3.3 ready to go?", [], COMPONENTS)
    assert found == Pick(lookup=Lookup.READINESS, component="payments-gw", version="3.3.0")


def test_a_readiness_read_may_use_the_earlier_turn_for_the_version() -> None:
    history = [Turn(question="what ships before payments-gw 3.3.0?", lookup="ships_before",
                    component="payments-gw", version="3.3.0")]
    model = FakeModel([reply("readiness", "payments-gw", "")])
    found = pick(model, "and is it ready?", history, COMPONENTS)
    assert (found.component, found.version) == ("payments-gw", "3.3.0")


def test_a_go_proposal_needs_the_release_written_in_this_question() -> None:
    history = [Turn(question="is payments-gw 3.3.0 ready?", lookup="readiness",
                    component="payments-gw", version="3.3.0")]
    model = FakeModel([reply("propose_go_no_go", "payments-gw", "3.3.0")])
    found = pick(model, "ok, propose go for it", history, COMPONENTS)
    assert found == Pick(lookup=Lookup.PROPOSE_GO_NO_GO, component="", version="")


def test_a_go_proposal_with_the_release_spelled_out_keeps_it() -> None:
    model = FakeModel([reply("propose_go_no_go", "cart-api", "9.9.9")])
    found = pick(model, "propose go for payments-gw 3.3.0", [], COMPONENTS)
    assert found == Pick(lookup=Lookup.PROPOSE_GO_NO_GO, component="payments-gw",
                         version="3.3.0")  # the model's guess is ignored
