"""The topic rail (SPEC-005-R8)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import yaml

EXAMPLES = Path(__file__).with_name("topics.yaml")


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


def load_examples() -> list[str]:
    data = yaml.safe_load(EXAMPLES.read_text(encoding="utf-8"))
    return [str(line).strip() for line in data["examples"]]


class MiniLM:
    """A 22M-parameter sentence encoder (all-MiniLM-L6-v2, Apache-2.0), on the CPU."""

    def __init__(self, model_dir: Path) -> None:
        from sentence_transformers import SentenceTransformer  # slow import, so lazy

        self._model = SentenceTransformer(str(model_dir), device="cpu")

    def embed(self, texts: list[str]) -> list[list[float]]:
        rows = self._model.encode(texts, normalize_embeddings=True)
        return [[float(v) for v in row] for row in rows]
