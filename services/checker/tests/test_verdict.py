"""Severity and the verdict (SPEC-009-R4)."""
# covers: SPEC-009-R4

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from checker_cases import FAILS, GOOD
from thalam_checker import checks
from thalam_checker.model import SEVERITY, Result
from thalam_checker.verdict import verdict


def test_the_severity_table_is_questions_5_of_the_spec_exactly() -> None:
    blocking = {n for n, s in SEVERITY.items() if s == "blocking"}
    advisory = {n for n, s in SEVERITY.items() if s == "advisory"}
    assert blocking == {"ci_green", "scope_done", "scan_no_critical", "upstream_ready",
                        "change_approved", "in_window", "not_frozen", "order_ok"}
    assert advisory == {"image_signed", "sbom_present", "rollback_plan", "window_overlap"}


def test_a_clean_run_is_go() -> None:
    assert verdict(checks.evaluate(GOOD)) == "go"


@pytest.mark.parametrize(("name", "change", "reason"), FAILS)
def test_a_failure_decides_by_its_severity(name: str, change: dict[str, Any],
                                           reason: str) -> None:
    results = checks.evaluate(replace(GOOD, **change))
    expected = "no-go" if SEVERITY[name] == "blocking" else "go"
    assert verdict(results) == expected, (name, reason)


def test_an_unknown_blocking_check_is_no_go_and_an_unknown_advisory_one_is_not() -> None:
    blocking = Result("ci_green", "blocking", "unknown", "no_evidence", "")
    advisory = Result("sbom_present", "advisory", "unknown", "no_evidence", "")
    ok = Result("scope_done", "blocking", "pass", "ok", "")
    assert verdict([ok, blocking]) == "no-go"
    assert verdict([ok, advisory]) == "go"
