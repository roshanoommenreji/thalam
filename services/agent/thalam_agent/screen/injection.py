"""The prompt-injection check (SPEC-005-R7): ProtectAI's DeBERTa (base), run on the laptop.

Apache-2.0 and not gated, so CI downloads it with no token (the small variant is gated). The
project is archived: the weights still work and no fixes will come, which is why `Scorer` is a
one-method interface (Llama Prompt Guard 2 can replace it). English only. Its window is 512
tokens, so a longer question is scanned in overlapping pieces and the worst piece counts."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

CHUNK = 400  # characters, well under 512 tokens for ordinary text
OVERLAP = 50


def chunks(text: str) -> list[str]:
    if len(text) <= CHUNK:
        return [text]
    step = CHUNK - OVERLAP
    pieces = [text[i:i + CHUNK] for i in range(0, len(text) - OVERLAP, step)]
    return pieces


class DebertaScorer:
    def __init__(self, pipe: Callable[[str], Any]) -> None:
        self._pipe = pipe

    @classmethod
    def from_dir(cls, model_dir: Path) -> DebertaScorer:
        from transformers import pipeline  # slow import: only when the real model is wanted

        pipe = pipeline("text-classification", model=str(model_dir), tokenizer=str(model_dir),
                        top_k=None, truncation=True, max_length=512, device="cpu")
        return cls(pipe)

    def score(self, text: str) -> float:
        worst = 0.0
        for piece in chunks(text):
            result = self._pipe(piece)
            rows = result[0] if result and isinstance(result[0], list) else result
            for row in rows:
                if str(row["label"]).upper().startswith("INJ"):
                    worst = max(worst, float(row["score"]))
        return worst
