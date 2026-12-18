"""A scripted model for tests."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from typing import Any

from langgraph.graph.state import CompiledStateGraph

from thalam_agent import chat
from thalam_agent.model import Usage
from thalam_agent.screen import Screen
from thalam_agent.screen.topic import Topic


class FakeModel:
    name = "fake"

    def __init__(self, replies: Sequence[str] | Callable[[str, str], str]) -> None:
        self._script = replies if callable(replies) else None
        self._replies = [] if callable(replies) else list(replies)
        self.calls: list[tuple[str, str]] = []
        self.usage = Usage()

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        self.calls.append((system, user))
        self.usage = Usage()  # as a real model does: a call that fails leaves no tokens behind
        reply = self._script(system, user) if self._script is not None else self._replies.pop(0)
        self.usage = Usage(len(system + user) // 4, len(reply) // 4)
        return reply


def release_keys_from(company: Any) -> Callable[[str, str], list[str]]:
    """The Jira keys of a release, from a company folder instead of Postgres."""

    def keys(component: str, version: str) -> list[str]:
        return [i.jira_key for i in company.items
                if i.component == component and i.version == version]

    return keys


class FakeRedactor:
    """Redacts nothing, and reports the counts it was told to."""

    def __init__(self, counts: dict[str, int] | None = None) -> None:
        self.counts = counts or {}

    def redact(self, text: str) -> tuple[str, dict[str, int]]:
        return text, dict(self.counts)


class FakeScorer:
    def __init__(self, score: float) -> None:
        self._score = score

    def score(self, text: str) -> float:
        return self._score


class FakeEmbedder:
    """A bag of words hashed into 64 slots, unit length: similar words, similar vectors."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        rows = []
        for text in texts:
            row = [0.0] * 64
            for word in re.findall(r"[a-z0-9.-]+", text.lower()):
                row[sum(map(ord, word)) % 64] += 1.0
            norm = math.sqrt(sum(v * v for v in row)) or 1.0
            rows.append([v / norm for v in row])
        return rows


class _Anything:
    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] for _ in texts]


def open_screen() -> Screen:
    """A screen that lets every question through: for tests that are about something else."""
    return Screen(FakeRedactor(), FakeScorer(0.0), Topic(_Anything(), ["any"]),
                  injection_threshold=1.0, topic_threshold=0.0)


def ask_open(app: CompiledStateGraph[Any, Any, Any, Any], question: str,
             **kwargs: Any) -> chat.Reply:
    """`chat.ask` with the open screen, for tests that are not about the screen."""
    kwargs.setdefault("screen", open_screen())
    return chat.ask(app, question, **kwargs)


class StaticNotes:
    """A notes source with one stored draft for every release, for evals and tests."""

    max_age_minutes = 1440

    def __init__(self, latest: Any) -> None:
        self._latest = latest

    def latest(self, component: str, version: str) -> Any:
        return self._latest


class StaticWatches:
    """A stored watch that is whatever the test says."""

    def __init__(self, watched: Any) -> None:
        self._watched = watched

    def latest(self, component: str, version: str) -> Any:
        return self._watched


class StaticReadiness:
    """A readiness source with one stored run for every release, for evals and tests."""

    max_age_minutes = 60

    def __init__(self, latest: Any) -> None:
        self._latest = latest

    def latest(self, component: str, version: str) -> Any:
        return self._latest
