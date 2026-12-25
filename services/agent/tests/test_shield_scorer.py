# covers: SPEC-024-R1, SPEC-024-R2, SPEC-024-R5
from __future__ import annotations

import json
from typing import Any

import pytest
from thalam_agent.screen import Screen
from thalam_agent.screen.shield import MONTHLY_LIMIT, ShieldScorer, ShieldUnavailable

ENDPOINT = "https://shield.invalid"


class Post:
    def __init__(self, status: int = 200, attack: bool = False, raises: Exception | None = None,
                 reply: str | None = None) -> None:
        self.calls: list[tuple[str, dict[str, str], bytes]] = []
        self._status, self._raises = status, raises
        self._reply = reply if reply is not None else json.dumps(
            {"userPromptAnalysis": {"attackDetected": attack}, "documentsAnalysis": []})

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float
                 ) -> tuple[int, str]:
        self.calls.append((url, headers, body))
        if self._raises:
            raise self._raises
        return self._status, self._reply


class Redact:
    def redact(self, text: str) -> tuple[str, dict[str, int]]:
        return text, {}


class Fixed:
    def __init__(self, value: float) -> None:
        self.value = value

    def score(self, text: str) -> float:
        return self.value


def screen(shield: Any, deberta: float = 0.0, topic: float = 0.9) -> Screen:
    return Screen(Redact(), Fixed(deberta), Fixed(topic), injection_threshold=0.5,
                  topic_threshold=0.35, shield=shield)


def test_the_shield_flags_an_attack_the_local_check_missed() -> None:
    out = screen(ShieldScorer(ENDPOINT, "k", Post(attack=True))).check("what ships?")
    assert out.blocked and out.blocked_by() == "shield"


def test_the_local_check_still_blocks_when_the_shield_says_clean() -> None:
    out = screen(ShieldScorer(ENDPOINT, "k", Post(attack=False)), deberta=0.9).check("x")
    assert out.blocked and out.blocked_by() == "injection"


def test_both_clean_lets_the_question_through() -> None:
    out = screen(ShieldScorer(ENDPOINT, "k", Post())).check("what ships before cart-api 2.3?")
    assert not out.blocked and [v.layer for v in out.verdicts] == ["pii", "injection", "shield",
                                                                   "topic"]


def test_the_request_carries_the_text_in_one_field_and_the_key_in_a_header() -> None:
    post = Post()
    ShieldScorer(ENDPOINT, "secret-key", post).score("hello")
    url, headers, body = post.calls[0]
    assert url.startswith(ENDPOINT + "/contentsafety/text:shieldPrompt")
    assert headers["Ocp-Apim-Subscription-Key"] == "secret-key"
    assert json.loads(body) == {"userPrompt": "hello", "documents": []}


@pytest.mark.parametrize("post", [
    Post(raises=TimeoutError()), Post(status=429), Post(status=500), Post(reply="not json"),
    Post(reply="{}"),
])
def test_unavailable_falls_back_to_the_local_check(post: Post) -> None:
    out = screen(ShieldScorer(ENDPOINT, "k", post)).check("what ships before cart-api 2.3?")
    assert not out.blocked
    shield = next(v for v in out.verdicts if v.layer == "shield")
    assert shield.detail.startswith("unavailable") and not shield.blocked


def test_unavailable_never_lets_an_attack_past_the_local_check() -> None:
    out = screen(ShieldScorer(ENDPOINT, "k", Post(status=500)), deberta=0.9).check("x")
    assert out.blocked and out.blocked_by() == "injection"


def test_the_verdict_never_holds_the_question_or_the_key() -> None:
    out = screen(ShieldScorer(ENDPOINT, "secret-key", Post(attack=True))).check("my secret text")
    assert "my secret text" not in out.line() and "secret-key" not in out.line()


def test_counter_stops_at_limit() -> None:
    post = Post()
    scorer = ShieldScorer(ENDPOINT, "k", post, limit=3)
    for _ in range(3):
        scorer.score("q")
    with pytest.raises(ShieldUnavailable):
        scorer.score("q")
    assert len(post.calls) == 3


def test_a_long_question_costs_a_record_per_thousand_characters() -> None:
    scorer = ShieldScorer(ENDPOINT, "k", Post())
    scorer.score("x" * 2500)
    assert scorer.used == 3


def test_the_counter_resets_in_a_new_month() -> None:
    now = [1_767_225_600.0]  # 2026-01-01
    scorer = ShieldScorer(ENDPOINT, "k", Post(), limit=1, clock=lambda: now[0])
    scorer.score("q")
    now[0] += 40 * 86400
    scorer.score("q")


def test_the_limit_is_well_under_the_free_cap() -> None:
    assert MONTHLY_LIMIT <= 1500 < 5000


def test_the_endpoint_must_be_https() -> None:
    with pytest.raises(ValueError):
        ShieldScorer("http://x", "k", Post())
