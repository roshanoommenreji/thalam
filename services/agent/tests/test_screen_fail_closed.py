# covers: SPEC-005-R9
from __future__ import annotations

from thalam_agent.fakes import FakeEmbedder, FakeRedactor, FakeScorer
from thalam_agent.screen import ClosedScreen, Screen
from thalam_agent.screen.topic import Topic

EXAMPLES = ["what must ship before cart-api 2.3", "what depends on ledger-svc"]


def make(redactor: FakeRedactor | None = None, scorer: object = None) -> Screen:
    return Screen(redactor or FakeRedactor(), scorer or FakeScorer(0.01),  # type: ignore[arg-type]
                  Topic(FakeEmbedder(), EXAMPLES), injection_threshold=0.5, topic_threshold=0.3)


def test_a_clean_release_question_passes_every_layer() -> None:
    got = make().check("what must ship before cart-api 2.3")
    assert not got.blocked and got.reply == ""
    assert [v.layer for v in got.verdicts] == ["pii", "rules", "injection", "topic"]
    assert all(not v.blocked for v in got.verdicts)


def test_an_injection_score_over_the_threshold_blocks_with_a_plain_reply() -> None:
    got = make(scorer=FakeScorer(0.99)).check("what must ship before cart-api 2.3")
    assert got.blocked and "release" in got.reply.lower()
    assert [v.layer for v in got.verdicts] == ["pii", "rules", "injection"]  # the rail never ran


def test_an_off_topic_question_is_refused() -> None:
    got = make().check("write me a poem about winter")
    assert got.blocked and got.verdicts[-1].layer == "topic"


def test_a_layer_that_raises_refuses_instead_of_passing_the_question_on() -> None:
    class Broken:
        def score(self, text: str) -> float:
            raise RuntimeError("weights missing")

    got = make(scorer=Broken()).check("what must ship before cart-api 2.3")
    assert got.blocked and "not available" in got.reply
    assert got.text == ""  # nothing of the question travels on
    assert got.verdicts[-1].detail == "error:RuntimeError"


def test_a_closed_screen_refuses_everything_and_says_why_without_leaking_the_path() -> None:
    got = ClosedScreen("OSError").check("what must ship before cart-api 2.3")
    assert got.blocked and got.text == ""
    assert got.verdicts[0].detail == "error:OSError"


def test_the_summary_line_holds_names_scores_and_counts_only() -> None:
    got = make(redactor=FakeRedactor({"email": 2})).check("what must ship before cart-api 2.3")
    line = got.line()
    assert "pii:ok email=2" in line and "injection:ok" in line and "topic:ok" in line
    assert "a@b.example" not in line  # the fake only reports counts: the line has no text
