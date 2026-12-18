"""One watch signal as a line of fixed words and numbers (SPEC-011-R13).

The Slack card and the chat both print this, so a person reads the same figures in both. The only
values that vary are numbers from the database and two fixed words; anything else is refused.
"""

from __future__ import annotations

RESULT = {"pass": "within limits", "fail": "OUTSIDE limits", "unknown": "NOT MEASURED"}
_PERCENT = ("errors", "saturation")
_UNIT = {"latency": " s", "traffic": " req/s"}
ORDER = ("errors", "latency", "traffic", "saturation")


def _number(name: str, value: float | None) -> str:
    if value is None:
        return "no data"
    if name in _PERCENT:
        return f"{float(value) * 100:.1f}%"
    return f"{float(value):.2f}{_UNIT[name]}"


def signal_line(name: str, baseline: float | None, observed: float | None, result: str) -> str:
    if name not in ORDER or result not in RESULT:
        raise ValueError("not a watch signal")
    label = "p95 latency" if name == "latency" else name
    return (f"{label}: {_number(name, baseline)} before, {_number(name, observed)} after, "
            f"{RESULT[result]}")
