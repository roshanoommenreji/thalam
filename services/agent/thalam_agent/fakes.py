"""A scripted model for tests."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from thalam_agent.model import Usage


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
            norm = sum(v * v for v in row) ** 0.5 or 1.0
            rows.append([v / norm for v in row])
        return rows
