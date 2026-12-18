"""Healthy, degraded or unknown (SPEC-011-R4, R5). Pure: numbers in, a verdict out.

The thresholds are fixed here (SPEC-011 question 5) and no model is asked. A number that could not
be read, or a period with fewer than four fifths of its samples, makes the signal `unknown`, and one
unknown signal makes the whole verdict unknown: a watch that could not see must not say "healthy".
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

NAMES = ("errors", "latency", "traffic", "saturation")
ENOUGH = 0.8  # of the expected samples, in each period
MAX_ERRORS, ERRORS_ABOVE = 0.05, 0.02  # a ratio; and points above the baseline
MAX_LATENCY_TIMES = 1.5
MIN_TRAFFIC_TIMES = 0.5
MAX_SATURATION = 0.90
_SLACK = 1e-9  # 0.01 + 0.02 is not exactly 0.03: a value at a limit passes

_OK: dict[str, Callable[[float, float], bool]] = {  # (baseline, observed) -> within limits
    "errors": lambda b, o: o <= MAX_ERRORS + _SLACK and o <= b + ERRORS_ABOVE + _SLACK,
    "latency": lambda b, o: o <= b * MAX_LATENCY_TIMES + _SLACK,
    "traffic": lambda b, o: o >= b * MIN_TRAFFIC_TIMES - _SLACK,
    "saturation": lambda b, o: o <= MAX_SATURATION + _SLACK,
}


@dataclass(frozen=True)
class Period:
    errors: float | None  # error ratio, 0..1
    latency: float | None  # p95 seconds, averaged over the period
    traffic: float | None  # requests a second
    saturation: float | None  # 0..1
    samples: int
    expected: int

    def thin(self) -> bool:
        return self.samples < ENOUGH * self.expected


@dataclass(frozen=True)
class Signal:
    name: str
    baseline: float | None
    observed: float | None
    result: str  # pass | fail | unknown


def judge(baseline: Period, observed: Period) -> tuple[str, tuple[Signal, ...]]:
    """(verdict, the four signals in their fixed order)."""
    blind = baseline.thin() or observed.thin()
    found = []
    for name in NAMES:
        before, after = getattr(baseline, name), getattr(observed, name)
        if blind or before is None or after is None:
            result = "unknown"
        else:
            result = "pass" if _OK[name](before, after) else "fail"
        found.append(Signal(name, before, after, result))
    results = {s.result for s in found}
    verdict = ("unknown" if "unknown" in results
               else "degraded" if "fail" in results else "healthy")
    return verdict, tuple(found)
