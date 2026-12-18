"""The policy engine call: one policy file, the real `opa`, and a closed door when it breaks
(SPEC-007-R4, R5).

The rules themselves are tested in policy/policy_test.rego (`make policy-test`). This file tests
the Python side: that the real binary agrees with them, that there is one copy of the policy, and
that anything the engine does wrong becomes `never`, never an allowance.
"""
# covers: SPEC-007-R4, SPEC-007-R5

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from thalam_shared import policy
from thalam_shared.policy import UNAVAILABLE, Verdict, WatchInput, classify

REQUIRE = "THALAM_REQUIRE_OPA"
ROOT = Path(__file__).resolve().parents[3]


def _need_opa() -> None:
    if policy.opa_binary() is None:
        message = "no opa binary: run `make opa-install`"
        if os.environ.get(REQUIRE) == "1":
            pytest.fail(f"{message} ({REQUIRE}=1, so this fails rather than skips)")
        pytest.skip(message)


def _answer(text: str) -> policy.Run:
    return lambda _document: text


def test_the_real_engine_agrees_with_the_rules() -> None:
    _need_opa()
    ask = Verdict(klass="ask", reason="")
    assert classify("jira.create_version", "ready", False) == ask
    assert classify("servicenow.create_change", "change_approved", False) == ask
    assert classify("jira.create_version", "ready", True) == Verdict(klass="never",
                                                                     reason="freeze")
    for state in ("released", "rolled_back", "cancelled"):
        assert classify("servicenow.create_change", state, False) == Verdict(
            klass="never", reason="state_final")
    assert classify("servicenow.close_change", "verifying", False, outcome="successful",
                    post_release_check=False,
                    watch=WatchInput("healthy", True)) == Verdict(klass="never",
                                                         reason="no_post_release_check")
    assert classify("slack.post", "ready", False) == Verdict(klass="never", reason="unknown")


# covers: SPEC-011-R8
# covers: SPEC-011-R9
def test_the_real_engine_reads_a_watch() -> None:
    healthy = WatchInput("healthy", True)
    assert classify("jira.release_version", "verifying", True,
                    watch=healthy).allowed_to_ask
    assert classify("rollback.recommend", "verifying", False,
                    watch=healthy).reason == "watch_not_degraded"
    assert classify("jira.release_version", "verifying", False).reason == "unknown"


def test_there_is_one_copy_of_the_policy() -> None:
    found = sorted(
        path.relative_to(ROOT).as_posix() for path in ROOT.rglob("*.rego")
        if not {".venv", "node_modules", ".tools", ".git"} & set(path.parts)
        and not path.name.endswith("_test.rego"))
    assert found == ["policy/policy.rego"]
    assert policy.POLICY == ROOT / "policy" / "policy.rego"


def test_nothing_else_runs_opa() -> None:
    """Neither the agent nor the executor keeps rules of its own: both call classify()."""
    for path in (ROOT / "services").rglob("*.py"):
        if "tests" in path.parts or path.name == "policy.py":
            continue
        source = path.read_text(encoding="utf-8")
        assert "policy.rego" not in source, path
        assert not ("subprocess" in source and "opa" in source.lower()), path


@pytest.mark.parametrize("answer", [
    "",                                                        # no answer at all
    "undefined",                                               # opa's word for nothing
    "not json",
    '{"class": "auto", "reason": ""}',                         # there is no auto
    '{"class": "allow", "reason": ""}',
    '{"class": "ask"}',                                        # no reason
    '{"class": "ask", "reason": "", "extra": 1}',
    '{"class": "never", "reason": "because I said so"}',       # a word outside the vocabulary
    "[]", "null", "true",
])
def test_an_answer_that_is_not_ask_or_never_is_never(answer: str) -> None:
    assert classify("jira.create_version", "ready", False, run=_answer(answer)) == UNAVAILABLE


@pytest.mark.parametrize("failure", [
    FileNotFoundError("opa"), RuntimeError("exit 1"),
    subprocess.TimeoutExpired("opa", 10), PermissionError("x"),
])
def test_a_missing_slow_or_failing_engine_is_never(failure: Exception) -> None:
    def broken(_document: str) -> str:
        raise failure

    assert classify("jira.create_version", "ready", False, run=broken) == UNAVAILABLE
    assert UNAVAILABLE == Verdict(klass="never", reason="unavailable")


def test_the_engine_is_given_the_facts_and_nothing_else() -> None:
    seen: list[str] = []

    def spy(document: str) -> str:
        seen.append(document)
        return '{"class": "ask", "reason": ""}'

    classify("servicenow.close_change", "verifying", False, outcome="successful",
             post_release_check=True, run=spy)
    assert seen == ['{"step": "servicenow.close_change", "release": {"state": "verifying", '
                    '"in_freeze": false}, "outcome": "successful", "post_release_check": true}']


def test_the_verdict_cannot_hold_auto() -> None:
    with pytest.raises(ValueError):
        Verdict.model_validate({"class": "auto", "reason": ""})
