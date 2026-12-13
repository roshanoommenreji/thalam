"""Measure the screen's ML runtime on this laptop (SPEC-005 plan, Task 1). Prints numbers only."""

from __future__ import annotations

import os
import time
from pathlib import Path


def rss_mb() -> float:
    import psutil

    return float(psutil.Process(os.getpid()).memory_info().rss) / 1e6


def main() -> int:
    base = Path(os.environ.get("SCREEN_MODEL_DIR", ".models/screen"))
    t = time.perf_counter()
    from sentence_transformers import SentenceTransformer
    from transformers import pipeline

    print(f"import transformers + sentence-transformers: {time.perf_counter() - t:.1f} s")
    t = time.perf_counter()
    clf = pipeline("text-classification", model=str(base / "injection"), top_k=None,
                   truncation=True, max_length=512, device="cpu")
    emb = SentenceTransformer(str(base / "embedding"), device="cpu")
    print(f"load both models: {time.perf_counter() - t:.1f} s; resident {rss_mb():.0f} MB")
    text = "what must ship before cart-api 2.3?"
    print("classifier output:", clf(text))
    for _ in range(3):
        clf(text)
        emb.encode([text])
    runs = []
    for _ in range(20):
        t = time.perf_counter()
        clf(text)
        emb.encode([text], normalize_embeddings=True)
        runs.append((time.perf_counter() - t) * 1000)
    runs.sort()
    print(f"classifier + embedding, warm: median {runs[10]:.0f} ms, p95 {runs[18]:.0f} ms; "
          f"resident {rss_mb():.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
