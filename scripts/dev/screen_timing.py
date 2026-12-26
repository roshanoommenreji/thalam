"""Per-layer timing of the input screen on warm models (SPEC-005-R14).

`uv run python scripts/dev/screen_timing.py` loads the real screen, warms it with three
questions, runs every question in evals/screen (benign, topic, injection) and prints the 95th
percentile of each layer and of a whole question. It reports against TARGET_MS and exits 1 when
over; it is not a CI gate (the spec says "measured and reported"), because a shared runner's speed
says little about a laptop's."""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

TARGET_MS = 1500  # SPEC-005's budget for the whole screen, p95, warm
LAYERS = ("pii", "rules", "injection", "topic")
EVALS = Path(__file__).resolve().parents[2] / "evals" / "screen"


def percentile(values: list[float], pct: int) -> float:
    """Nearest rank: for 20 values, p95 is the 19th smallest."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = -(-pct * len(ordered) // 100)  # ceiling without floats
    return ordered[max(rank, 1) - 1]


def summarise(rows: list[tuple[str, float]], questions: list[float]) -> dict[str, float]:
    """`rows` are (layer, ms) over every question; `questions` the sum of one question's layers."""
    by: dict[str, list[float]] = defaultdict(list)
    for layer, ms in rows:
        by[layer].append(ms)
    got = {layer: percentile(by[layer], 95) for layer in LAYERS if by[layer]}
    got["total"] = percentile(questions, 95)
    return got


def report(p95: dict[str, float], target: int = TARGET_MS) -> tuple[str, int]:
    parts = [f"{layer} p95 {p95[layer]:.0f} ms" for layer in LAYERS if layer in p95]
    parts.append(f"total p95 {p95['total']:.0f} ms (target {target})")
    return " | ".join(parts), 0 if p95["total"] <= target else 1


def questions_from(root: Path = EVALS) -> list[str]:
    import yaml

    out: list[str] = []
    for name in ("benign.yaml", "injection.yaml"):
        out += [row["q"] for row in yaml.safe_load((root / name).read_text("utf-8"))]
    topics = yaml.safe_load((root / "topic.yaml").read_text("utf-8"))
    return out + list(topics["on_topic"]) + list(topics["off_topic"])


def main() -> int:
    from thalam_agent.screen import ClosedScreen
    from thalam_agent.screen.load import load_screen
    from thalam_shared.env import setting

    known = ["cart-api", "ledger-svc", "pricing-svc", "catalog-svc", "web-shop"]
    screen = load_screen(setting, lambda: known)
    if isinstance(screen, ClosedScreen):
        print("the screen did not load: run `make screen-models`", file=sys.stderr)
        return 2
    questions = questions_from()
    for warm in questions[:3]:
        screen.check(warm)
    rows: list[tuple[str, float]] = []
    totals: list[float] = []
    for question in questions:
        verdicts = screen.check(question).verdicts
        rows += [(v.layer, float(v.ms)) for v in verdicts if v.layer in LAYERS]
        totals.append(float(sum(v.ms for v in verdicts if v.layer in LAYERS)))
    line, code = report(summarise(rows, totals))
    print(f"{len(questions)} questions: {line}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
