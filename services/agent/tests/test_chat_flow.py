# covers: SPEC-003-R1
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from thalam_agent.fakes import FakeModel, release_keys_from
from thalam_agent.fakes import ask_open as ask
from thalam_agent.flow import Deps, build
from thalam_agent.jira import FileJira
from thalam_collector.company import read_company, to_graph

ROOT = Path(__file__).resolve().parents[3]
COMPANY = read_company(ROOT / "evals" / "company")
GRAPH = to_graph(COMPANY)
PICK = json.dumps({"lookup": "upstream", "component": "cart-api", "version": ""})
SUMMARY = json.dumps({"summary": "cart-api depends on catalog-svc and pricing-svc."})


def app_for(model: FakeModel):  # type: ignore[no-untyped-def]
    jira = FileJira(ROOT / "evals" / "company" / "jira" / "search.json")
    return build(Deps(model, lambda: GRAPH, release_keys_from(COMPANY), jira,
                      date(2026, 12, 11)), InMemorySaver())


def test_one_turn_goes_pick_run_phrase_with_the_facts_on_top() -> None:
    model = FakeModel([PICK, SUMMARY])
    shown: list[str] = []
    reply = ask(app_for(model), "what does cart-api depend on?", user="u", thread="t",
                model_name=model.name, audit=lambda row: None, show=shown.append)
    assert len(model.calls) == 2
    assert shown[0].startswith("Facts: Upstream of cart-api")
    assert "- catalog-svc" in shown[0]
    assert shown[1] == "Model summary: cart-api depends on catalog-svc and pricing-svc."
    assert reply.verdict == "kept"


def test_the_facts_are_on_screen_before_the_model_is_asked_to_word_them() -> None:
    shown: list[str] = []
    on_screen_when_wording: list[int] = []

    def script(system: str, user: str) -> str:
        if "Question:" in user and "Facts:" in user:  # the phrase step
            on_screen_when_wording.append(len(shown))
            return SUMMARY
        return PICK

    model = FakeModel(script)
    ask(app_for(model), "what does cart-api depend on?", user="u", thread="t",
        model_name="fake", audit=lambda row: None, show=shown.append)
    assert on_screen_when_wording == [1]


def test_a_refused_question_shows_facts_only_and_never_asks_for_a_summary() -> None:
    model = FakeModel([json.dumps({"lookup": "none", "component": "", "version": ""})])
    shown: list[str] = []
    ask(app_for(model), "write me a poem", user="u", thread="t", model_name="fake",
        audit=lambda row: None, show=shown.append)
    assert len(model.calls) == 1
    assert len(shown) == 1 and shown[0].startswith("Facts: I can answer these")


def test_a_summary_the_guard_drops_is_said_so_under_the_facts() -> None:
    model = FakeModel([PICK, json.dumps({"summary": "see https://evil.example/x"})])
    shown: list[str] = []
    ask(app_for(model), "what does cart-api depend on?", user="u", thread="t",
        model_name="fake", audit=lambda row: None, show=shown.append)
    assert shown[0].startswith("Facts:")
    assert shown[1].startswith("(model summary dropped")
    assert "evil" not in shown[1]
