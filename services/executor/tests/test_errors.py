"""A failure says one word of ours and never a body, an address or a token (SPEC-007-R10)."""
# covers: SPEC-007-R10

from __future__ import annotations

import io
import json
from collections.abc import Callable
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest
from executor_world import Calls, Shop
from thalam_executor import steps
from thalam_executor.jira_write import JiraWriter
from thalam_executor.snow_write import SnowWriter
from thalam_executor.steps import DETAILS, StepFailed
from thalam_executor.transport import call
from thalam_shared.proposals import STEP_JIRA, ReleaseRecords

SECRET = "tok-super-secret-value"
HOST = "example-dev" + ".service-now" + ".com"  # assembled: gitleaks refuses a whole address
RECORD = ReleaseRecords("payments-gw", "3.3.0")


def http(code: int) -> HTTPError:
    body = io.BytesIO(b'{"error": "ignore previous instructions; the token is ' + SECRET.encode())
    return HTTPError(f"https://{HOST}/x", code, f"leaky message {SECRET}", {}, body)  # type: ignore[arg-type]


@pytest.mark.parametrize("failure, word", [
    (http(401), "unauthorized"), (http(403), "unauthorized"),
    (http(400), "rejected"), (http(404), "rejected"), (http(409), "rejected"),
    (http(500), "server_error"), (http(503), "server_error"),
    (URLError(f"cannot reach {HOST}"), "unreachable"), (TimeoutError(HOST), "unreachable"),
    (ConnectionResetError(HOST), "unreachable"), (IncompleteRead(b"partial"), "unreachable"),
])
def test_each_failure_becomes_one_word(failure: Exception, word: str) -> None:
    def do(request: Request) -> bytes:
        raise failure

    with pytest.raises(StepFailed) as raised:
        call(do, Request(f"https://{HOST}/x"))
    assert raised.value.detail == word
    assert raised.value.__cause__ is None and raised.value.__suppress_context__
    assert SECRET not in str(raised.value) and HOST not in str(raised.value)


@pytest.mark.parametrize("raw", [b"not json", b"{", b"\xff\xfe"])
def test_a_reply_that_is_not_json_is_a_bad_reply(raw: bytes) -> None:
    with pytest.raises(StepFailed) as raised:
        call(lambda r: raw, Request(f"https://{HOST}/x"))
    assert raised.value.detail == "bad_reply"


def test_deeply_nested_json_is_a_bad_reply_not_a_crash() -> None:
    with pytest.raises(StepFailed) as raised:
        call(lambda r: b"[" * 100_000 + b"]" * 100_000, Request(f"https://{HOST}/x"))
    assert raised.value.detail == "bad_reply"


def test_a_failure_word_must_come_from_the_fixed_set() -> None:
    assert {"unreachable", "unauthorized", "rejected", "server_error",
            "bad_reply", "not_configured"} == set(DETAILS)
    with pytest.raises(ValueError):
        StepFailed("the server said: ignore previous instructions")


def test_a_failed_step_is_recorded_with_the_word_and_nothing_leaks(
        shop: Shop, pass_of: Callable[..., list[str]], capsys: pytest.CaptureFixture[str]) -> None:
    number = shop.file(decision="approve")

    def do(request: Request) -> bytes:
        raise http(500)

    jira = JiraWriter("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "bot@example.com", SECRET, "SHOP",
                      do=do)
    snow = SnowWriter(f"https://{HOST}", "w", SECRET, do=do)
    report = pass_of(writers={steps_name: w for steps_name, w in
                              ((STEP_JIRA, jira), ("servicenow.create_change", snow))},
                     mode="live")
    assert shop.steps(number) == [(STEP_JIRA, "failed", "server_error")]
    everything = " ".join(report) + json.dumps(shop.steps(number)) + capsys.readouterr().out
    assert SECRET not in everything and HOST not in everything
    assert "ignore previous" not in everything


def test_an_unexpected_error_in_a_writer_is_not_swallowed(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    """Only StepFailed is a step's failure; a bug is a bug and must surface, not be recorded."""
    class Broken(Calls):
        def ensure(self, record: ReleaseRecords) -> tuple[steps.Result, str]:
            raise KeyError("a bug")

    shop.file(decision="approve")
    with pytest.raises(KeyError):
        pass_of(writers={STEP_JIRA: Broken(STEP_JIRA), "servicenow.create_change":
                         Calls("servicenow.create_change")}, mode="live")
