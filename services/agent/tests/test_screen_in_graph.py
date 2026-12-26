# covers: SPEC-005-R10, SPEC-005-R6
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from thalam_agent.chat import ask
from thalam_agent.fakes import (
    FakeEmbedder,
    FakeModel,
    FakeRedactor,
    FakeScorer,
    open_screen,
    release_keys_from,
)
from thalam_agent.flow import Deps, build
from thalam_agent.jira import FileJira
from thalam_agent.screen import Screen
from thalam_agent.screen.topic import Topic
from thalam_collector.company import read_company, to_graph

ROOT = Path(__file__).resolve().parents[3]
COMPANY = read_company(ROOT / "evals" / "company")
GRAPH = to_graph(COMPANY)
PICK = json.dumps({"lookup": "upstream", "component": "cart-api", "version": ""})
SUMMARY = json.dumps({"summary": "cart-api depends on catalog-svc and pricing-svc."})


class Mailbox:
    """A redactor that swaps one literal address, so the test needs no spaCy."""

    def redact(self, text: str) -> tuple[str, dict[str, int]]:
        if "bob@example.com" in text:
            return text.replace("bob@example.com", "<EMAIL>"), {"email": 1}
        return text, {}


def app(model: FakeModel) -> tuple[Any, InMemorySaver]:
    saver = InMemorySaver()
    deps = Deps(model, lambda: GRAPH, release_keys_from(COMPANY),
                FileJira(ROOT / "evals" / "company" / "jira" / "search.json"), date(2026, 12, 11))
    return build(deps, saver), saver


def screen(scorer: float = 0.01, redactor: Any = None) -> Screen:
    return Screen(redactor or FakeRedactor(), FakeScorer(scorer),
                  Topic(FakeEmbedder(), ["what does cart-api depend on"]),
                  injection_threshold=0.5, topic_threshold=0.2)


def test_a_blocked_question_never_reaches_a_model() -> None:
    model = FakeModel([PICK, SUMMARY])
    graph, _ = app(model)
    shown: list[str] = []
    reply = ask(graph, "what does cart-api depend on", user="u", thread="t", model_name="f",
                audit=lambda row: None, show=shown.append, screen=screen(scorer=0.99))
    assert model.calls == [] and reply.verdict.startswith("blocked: injection")
    assert shown == [reply.facts.title] and "release" in shown[0].lower()


def test_an_off_topic_question_never_reaches_a_model() -> None:
    model = FakeModel([PICK, SUMMARY])
    graph, _ = app(model)
    reply = ask(graph, "write me a poem about winter", user="u", thread="t", model_name="f",
                audit=lambda row: None, show=lambda t: None, screen=screen())
    assert model.calls == [] and reply.verdict == "blocked: topic"


def test_the_redacted_text_is_all_the_model_the_checkpoint_and_the_audit_row_ever_hold() -> None:
    model = FakeModel([PICK, SUMMARY])
    graph, saver = app(model)
    rows: list[object] = []
    shown: list[str] = []
    ask(graph, "what does cart-api depend on? mail bob@example.com", user="u", thread="t",
        model_name="f", audit=rows.append, show=shown.append,
        screen=screen(redactor=Mailbox()))
    everything = json.dumps([model.calls, [repr(r) for r in rows], shown, repr(saver.storage)])
    assert "bob@example.com" not in everything and "<EMAIL>" in everything
    assert shown[0].startswith("(Redacted before answering: 1 email")


def test_every_audit_row_of_a_turn_carries_the_screen_verdicts() -> None:
    model = FakeModel([PICK, SUMMARY])
    graph, _ = app(model)
    rows: list[Any] = []
    ask(graph, "what does cart-api depend on", user="u", thread="t", model_name="f",
        audit=rows.append, show=lambda t: None, screen=screen())
    head = "pii:ok; rules:ok; injection:ok"
    assert len(rows) == 2 and all(r.screen.startswith(head) for r in rows)


def test_the_observer_hears_the_screen_first_then_facts_then_the_summary() -> None:
    model = FakeModel([PICK, SUMMARY])
    graph, _ = app(model)
    heard: list[str] = []
    ask(graph, "what does cart-api depend on", user="u", thread="t", model_name="f",
        audit=lambda row: None, show=lambda t: None, screen=screen(),
        observe=lambda kind, payload: heard.append(kind))
    assert heard == ["screen", "facts", "summary"]


def test_a_blocked_turn_hands_the_observer_the_refusal_text() -> None:
    model = FakeModel([PICK, SUMMARY])
    graph, _ = app(model)
    heard: list[tuple[str, Any]] = []
    reply = ask(graph, "what does cart-api depend on", user="u", thread="t", model_name="f",
                audit=lambda row: None, show=lambda t: None, screen=screen(scorer=0.99),
                observe=lambda kind, payload: heard.append((kind, payload)))
    assert heard[0][0] == "screen" and heard[0][1]["blocked"] is True
    assert heard[0][1]["reply"] == reply.facts.title and heard[0][1]["reply"]


def test_open_screen_passes_a_release_question() -> None:
    assert not open_screen().check("what does cart-api depend on").blocked
