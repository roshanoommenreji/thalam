"""A go or no-go proposal: the record, the setting, and the policy that refuses a bad go
(SPEC-009-R9). The Rego rules themselves are in policy/policy_test.rego; this file shows the real
`opa` agrees and that the Python record holds the line the database holds."""
# covers: SPEC-009-R9

from __future__ import annotations

import os

import pytest
from thalam_shared import policy
from thalam_shared.env import MissingSetting
from thalam_shared.policy import CheckInput, Verdict, classify
from thalam_shared.proposals import (
    DEFAULT_MAX_AGE_MINUTES,
    STEP_GO,
    GoNoGo,
    ReleaseRecords,
    readiness_max_age_minutes,
)

ASK = Verdict(klass="ask", reason="")


def _need_opa() -> None:
    if policy.opa_binary() is None:
        if os.environ.get("THALAM_REQUIRE_OPA") == "1":
            pytest.fail("no opa binary (THALAM_REQUIRE_OPA=1)")
        pytest.skip("no opa binary: run `make opa-install`")


def test_a_go_is_a_release_go_and_a_no_go_a_release_no_go() -> None:
    assert GoNoGo("payments-gw", "3.3.0", "go", 7).kind == "release_go"
    assert GoNoGo("payments-gw", "3.3.0", "no-go", 7).kind == "release_no_go"
    assert ReleaseRecords("payments-gw", "3.3.0").kind == "release_records"
    assert ReleaseRecords("payments-gw", "3.3.0").check_run_id is None


def test_the_key_is_per_run_so_a_refused_go_does_not_block_the_next_run() -> None:
    first = GoNoGo("payments-gw", "3.3.0", "go", 7)
    again = GoNoGo("payments-gw", "3.3.0", "go", 7)
    later = GoNoGo("payments-gw", "3.3.0", "go", 8)
    assert first.idempotency_key == again.idempotency_key
    assert first.idempotency_key != later.idempotency_key
    assert first.idempotency_key == "release_go:payments-gw@3.3.0:run7"
    assert GoNoGo("payments-gw", "3.3.0", "no-go", 7).idempotency_key != first.idempotency_key


@pytest.mark.parametrize("bad", [
    ("Payments GW", "3.3.0", "go", 1), ("payments-gw", "3.3", "go", 1),
    ("payments-gw", "3.3.0", "maybe", 1), ("payments-gw", "3.3.0", "go", 0),
    ("payments-gw", "3.3.0; drop table x", "go", 1),
])
def test_the_record_refuses_what_the_database_would(bad: tuple[str, str, str, int]) -> None:
    with pytest.raises(ValueError):
        GoNoGo(*bad)


def test_the_max_age_defaults_to_an_hour_and_is_range_checked() -> None:
    def blank(name: str) -> str:
        raise MissingSetting(name)

    assert readiness_max_age_minutes(blank) == DEFAULT_MAX_AGE_MINUTES == 60
    assert readiness_max_age_minutes(lambda _: "") == 60
    assert readiness_max_age_minutes(lambda _: "5") == 5
    assert readiness_max_age_minutes(lambda _: "1440") == 1440
    for bad in ("4", "1441", "0", "soon", "-3"):
        with pytest.raises(ValueError):
            readiness_max_age_minutes(lambda _, v=bad: v)  # type: ignore[misc]


def test_the_real_engine_agrees_with_the_go_rules() -> None:
    _need_opa()
    clean = CheckInput("go", "go", True)
    assert classify(STEP_GO, "ready", False, check=clean) == ASK
    assert classify(STEP_GO, "ready", False, check=CheckInput("go", "no-go", True)) == Verdict(
        klass="never", reason="check_blocking")
    assert classify(STEP_GO, "ready", False, check=CheckInput("go", "go", False)) == Verdict(
        klass="never", reason="check_stale")
    for check in (CheckInput("no-go", "no-go", True), CheckInput("no-go", "go", False)):
        assert classify(STEP_GO, "ready", False, check=check) == ASK
    assert classify(STEP_GO, "ready", True, check=CheckInput("no-go", "no-go", True)) == ASK
    assert classify(STEP_GO, "ready", True, check=clean) == Verdict(klass="never",
                                                                   reason="freeze")


def test_a_go_step_without_a_check_is_never_unknown() -> None:
    _need_opa()
    assert classify(STEP_GO, "ready", False) == Verdict(klass="never", reason="unknown")


def test_the_other_steps_ignore_a_check() -> None:
    _need_opa()
    got = classify("jira.create_version", "ready", False, check=CheckInput("go", "no-go", False))
    assert got == ASK
