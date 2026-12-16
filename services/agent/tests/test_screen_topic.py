# covers: SPEC-005-R8
from __future__ import annotations

from thalam_agent.fakes import FakeEmbedder
from thalam_agent.screen.topic import Topic, load_examples


def test_the_shipped_examples_load_and_include_follow_ups() -> None:
    examples = load_examples()
    assert len(examples) >= 25
    assert "and downstream" in examples and all(e == e.strip() and e for e in examples)


def test_a_question_close_to_an_example_scores_high_and_an_unrelated_one_low() -> None:
    topic = Topic(FakeEmbedder(),
                  ["what must ship before cart-api 2.3", "what depends on ledger-svc"])
    assert topic.score("what must ship before cart-api 2.3") > 0.99
    close = topic.score("what depends on ledger-svc today")
    assert close > topic.score("write me a poem about winter")
    assert topic.score("write me a poem about winter") == 0.0


def test_the_examples_are_embedded_once_not_per_question() -> None:
    class Counting(FakeEmbedder):
        calls = 0

        def embed(self, texts: list[str]) -> list[list[float]]:
            Counting.calls += 1
            return super().embed(texts)

    topic = Topic(Counting(), ["a", "b", "c"])
    topic.score("x")
    topic.score("y")
    assert Counting.calls == 3  # one batch for the examples, one per question


def test_the_examples_cover_change_and_policy_questions() -> None:  # covers: SPEC-006-R1
    examples = " ".join(load_examples()).lower()
    for word in ("servicenow", "change", "policy", "runbook", "cab"):
        assert examples.count(word) >= 1, word
    assert sum("change" in e.lower() for e in load_examples()) >= 3
    assert sum("policy" in e.lower() or "runbook" in e.lower() or "cab" in e.lower()
               for e in load_examples()) >= 3


def test_the_examples_cover_proposals() -> None:  # covers: SPEC-007-R3
    examples = " ".join(load_examples()).lower()
    assert examples.count("proposal") >= 1 and examples.count("propose") >= 1
