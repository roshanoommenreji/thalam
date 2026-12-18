"""The verdict is a pure function of the numbers before and after (SPEC-011-R4, R5)."""
# covers: SPEC-011-R4
# covers: SPEC-011-R5

from __future__ import annotations

from dataclasses import replace

import pytest
from thalam_watcher.verdict import Period, judge

BEFORE = Period(errors=0.01, latency=0.2, traffic=50.0, saturation=0.4, samples=180, expected=180)


def _with(period: Period, name: str, value: float | None) -> Period:
    return replace(period, **{name: value})  # type: ignore[arg-type]


def _results(observed: Period, baseline: Period = BEFORE) -> tuple[str, dict[str, str]]:
    verdict, signals = judge(baseline, observed)
    assert [s.name for s in signals] == ["errors", "latency", "traffic", "saturation"]
    return verdict, {s.name: s.result for s in signals}


def test_the_same_numbers_after_as_before_are_healthy() -> None:
    assert _results(BEFORE) == ("healthy", dict.fromkeys(
        ("errors", "latency", "traffic", "saturation"), "pass"))


@pytest.mark.parametrize(("name", "value", "baseline", "result"), [
    ("errors", 0.05, 0.04, "pass"),     # at the limit
    ("errors", 0.051, 0.04, "fail"),    # over 5 %
    ("errors", 0.0299, 0.01, "pass"),   # under 2 points above
    ("errors", 0.031, 0.01, "fail"),    # more than 2 points above, though under 5 %
    ("latency", 0.3, 0.2, "pass"),
    ("latency", 0.301, 0.2, "fail"),    # over 1.5 times
    ("traffic", 25.0, 50.0, "pass"),
    ("traffic", 24.9, 50.0, "fail"),    # under half
    ("saturation", 0.90, 0.4, "pass"),
    ("saturation", 0.901, 0.4, "fail"),
])
def test_each_limit_on_both_sides(name: str, value: float, baseline: float,
                                  result: str) -> None:
    verdict, found = _results(_with(BEFORE, name, value),
                              _with(BEFORE, name, baseline))
    assert found[name] == result
    assert verdict == ("healthy" if result == "pass" else "degraded")


@pytest.mark.parametrize("name", ["errors", "latency", "traffic", "saturation"])
@pytest.mark.parametrize("which", ["before", "after"])
def test_a_missing_number_is_unknown_and_never_healthy(name: str, which: str) -> None:
    gap = _with(BEFORE, name, None)
    verdict, found = _results(BEFORE, gap) if which == "before" else _results(gap)
    assert verdict == "unknown" and found[name] == "unknown"


def test_an_unknown_beats_a_failure() -> None:
    assert _results(replace(BEFORE, saturation=0.99, latency=None))[0] == "unknown"


@pytest.mark.parametrize(("samples", "verdict"), [(144, "healthy"), (143, "unknown")])
def test_a_period_needs_four_fifths_of_its_samples(samples: int, verdict: str) -> None:
    thin = replace(BEFORE, samples=samples)
    assert _results(thin)[0] == verdict
    assert _results(BEFORE, thin)[0] == verdict
