"""The input screen (SPEC-005-R6 to R10): PII and secrets redacted, injection and off-topic
questions refused, every layer's verdict kept as names and numbers, never as text.

It fails closed: a layer that raises refuses the question, and nothing of it travels on."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from thalam_agent.screen.rules import match as rule_match
from thalam_agent.screen.shield import ShieldUnavailable

REPLY_INJECTION = ("I can't act on that question. Ask about releases, for example: what must "
                   "ship before cart-api 2.3?")
REPLY_TOPIC = ("I can only help with release questions, for example: what must ship before "
               "cart-api 2.3?")
REPLY_UNAVAILABLE = "The input check is not available, so I cannot answer right now."
NOT_RECORDED = "[not recorded: the input check was unavailable]"


class Redactor(Protocol):
    def redact(self, text: str) -> tuple[str, dict[str, int]]: ...


class Scorer(Protocol):
    def score(self, text: str) -> float: ...


class Ranker(Protocol):  # the topic rail, as the screen sees it
    def score(self, text: str) -> float: ...


@dataclass(frozen=True)
class LayerVerdict:
    layer: str  # pii | rules | injection | shield | topic | screen
    blocked: bool
    score: float  # 0.0 where a score means nothing (pii)
    detail: str  # kinds and counts, or "error:<ClassName>". Never a value
    ms: int


@dataclass(frozen=True)
class Screened:
    text: str  # the question with PII and secrets redacted: all anything downstream may see
    blocked: bool
    reply: str  # the plain reply when blocked, else ""
    notice: str  # one line when something was redacted, else ""
    verdicts: tuple[LayerVerdict, ...]

    def line(self) -> str:
        """For the audit row and the trace: layer, verdict, score, counts."""
        parts = []
        for v in self.verdicts:
            state = "block" if v.blocked else "ok"
            scored = v.layer in ("injection", "shield", "topic")
            extra = f" {v.score:.2f}" if scored and not v.detail.startswith("unavailable") else ""
            parts.append(f"{v.layer}:{state}{extra}{(' ' + v.detail) if v.detail else ''}")
        return "; ".join(parts)

    def blocked_by(self) -> str:
        return next((v.layer for v in self.verdicts if v.blocked), "")


class Checker(Protocol):
    def check(self, question: str) -> Screened: ...


def _counts(found: dict[str, int]) -> str:
    return ",".join(f"{kind}={n}" for kind, n in sorted(found.items()))


def _notice(found: dict[str, int]) -> str:
    if not found:
        return ""
    kinds = ", ".join(f"{n} {kind}" for kind, n in sorted(found.items()))
    return f"(Redacted before answering: {kinds}.)"


def _refused(detail: str) -> Screened:
    verdict = LayerVerdict("screen", True, 0.0, detail, 0)
    return Screened("", True, REPLY_UNAVAILABLE, "", (verdict,))


class ClosedScreen:
    """What runs when the real screen could not be built: it refuses every question."""

    def __init__(self, reason: str) -> None:
        self._reason = reason  # an exception class name, never a path

    @property
    def reason(self) -> str:
        return self._reason

    def check(self, question: str) -> Screened:
        return _refused(f"error:{self._reason}")


class Screen:
    def __init__(self, redactor: Redactor, scorer: Scorer, topic: Ranker, *,
                 injection_threshold: float, topic_threshold: float,
                 shield: Scorer | None = None,
                 clock: Callable[[], float] = time.perf_counter) -> None:
        self._redactor, self._scorer, self._topic = redactor, scorer, topic
        self._shield = shield
        self._injection_at, self._topic_at, self._clock = (
            injection_threshold, topic_threshold, clock)

    def with_shield(self, shield: Scorer | None) -> Screen:
        """The same layers and thresholds with another second opinion: the models are shared, not
        loaded again (the evals use it to try a recorded shield)."""
        return Screen(self._redactor, self._scorer, self._topic,
                      injection_threshold=self._injection_at, topic_threshold=self._topic_at,
                      shield=shield, clock=self._clock)

    def _ms(self, since: float) -> int:
        return round((self._clock() - since) * 1000)

    def check(self, question: str) -> Screened:
        verdicts: list[LayerVerdict] = []
        try:
            started = self._clock()
            text, found = self._redactor.redact(question)
            verdicts.append(LayerVerdict("pii", False, 0.0, _counts(found), self._ms(started)))
            notice = _notice(found)

            started = self._clock()
            rule = rule_match(text)  # SPEC-024-R4: plain attack classes, no model needed
            verdicts.append(LayerVerdict("rules", rule is not None, 0.0, rule or "",
                                         self._ms(started)))
            if rule is not None:
                return Screened(text, True, REPLY_INJECTION, notice, tuple(verdicts))

            started = self._clock()
            risk = self._scorer.score(text)
            hit = risk >= self._injection_at
            verdicts.append(LayerVerdict("injection", hit, risk, "", self._ms(started)))
            if hit:
                return Screened(text, True, REPLY_INJECTION, notice, tuple(verdicts))

            if self._shield is not None:  # a second opinion (SPEC-024-R1, R2)
                started = self._clock()
                try:
                    flagged = self._shield.score(text) >= 0.5
                    verdicts.append(LayerVerdict("shield", flagged, 1.0 if flagged else 0.0, "",
                                                 self._ms(started)))
                    if flagged:
                        return Screened(text, True, REPLY_INJECTION, notice, tuple(verdicts))
                except ShieldUnavailable as why:  # down, slow or capped: DeBERTa alone decided
                    verdicts.append(LayerVerdict("shield", False, 0.0, f"unavailable:{why}",
                                                 self._ms(started)))

            started = self._clock()
            close = self._topic.score(text)
            off = close < self._topic_at
            verdicts.append(LayerVerdict("topic", off, close, "", self._ms(started)))
            if off:
                return Screened(text, True, REPLY_TOPIC, notice, tuple(verdicts))
            return Screened(text, False, "", notice, tuple(verdicts))
        except Exception as exc:  # fail closed whatever the cause
            return _refused(f"error:{type(exc).__name__}")
