"""The run's verdict (SPEC-009-R4): go unless a blocking check failed or could not be answered.

Advisory results are in the report and never change the verdict. An `unknown` counts as a failure of
its check's severity, so a source that is down makes a blocking check hold the release back.
"""

from __future__ import annotations

from collections.abc import Iterable

from thalam_checker.model import Result


def verdict(results: Iterable[Result]) -> str:
    blocked = any(r.severity == "blocking" and r.result != "pass" for r in results)
    return "no-go" if blocked else "go"
