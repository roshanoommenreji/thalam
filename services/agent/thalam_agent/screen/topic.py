"""The topic rail (SPEC-005-R8)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...  # unit length


class Topic:
    """The highest cosine similarity between a question and any example question."""

    def __init__(self, embedder: Embedder, examples: Sequence[str]) -> None:
        self._embedder = embedder
        self._examples = embedder.embed(list(examples))

    def score(self, text: str) -> float:
        vector = self._embedder.embed([text])[0]
        return max(sum(a * b for a, b in zip(vector, example, strict=True))
                   for example in self._examples)
