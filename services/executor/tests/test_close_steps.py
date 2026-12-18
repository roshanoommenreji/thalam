"""Releasing the Jira version and closing the ServiceNow change, each once (SPEC-011-R10)."""
# covers: SPEC-011-R10

from __future__ import annotations

import json
from datetime import date
from urllib.parse import urlsplit
from urllib.request import Request

import pytest
from thalam_executor.jira_write import JiraReleaser
from thalam_executor.snow_write import SnowCloser
from thalam_executor.steps import StepFailed
from thalam_shared.proposals import CloseRelease

HEALTHY = CloseRelease("payments-gw", "3.2.0", "healthy", 7)
DEGRADED = CloseRelease("payments-gw", "3.2.0", "degraded", 7)
BASE = "https://" + "example-dev" + ".service-now.com"


class Jira:
    def __init__(self, versions: list[dict[str, object]]) -> None:
        self.versions = versions
        self.sent: list[tuple[str, str, object]] = []

    def __call__(self, request: Request) -> bytes:
        body = json.loads(request.data) if request.data else None  # type: ignore[arg-type]
        self.sent.append((request.get_method(), urlsplit(request.full_url).path, body))
        if request.get_method() == "GET":
            return json.dumps(self.versions).encode()
        return b'{"released": true}'


def _releaser(jira: Jira) -> JiraReleaser:
    return JiraReleaser("cloud", "bot@example.com", "tok", "SHOP", do=jira)


def test_the_version_is_found_by_name_and_marked_released_today() -> None:
    jira = Jira([{"name": "payments-gw 3.2.0", "id": "10001", "released": False}])
    assert _releaser(jira).ensure(HEALTHY) == ("done", "version 10001")
    method, path, body = jira.sent[-1]
    assert method == "PUT" and path.endswith("/version/10001")
    assert body == {"released": True, "releaseDate": date.today().isoformat()}


def test_a_released_version_is_left_alone() -> None:
    jira = Jira([{"name": "payments-gw 3.2.0", "id": "10001", "released": True}])
    assert _releaser(jira).ensure(HEALTHY) == ("already_done", "version released")
    assert [m for m, _, _ in jira.sent] == ["GET"]


@pytest.mark.parametrize("versions", [[], [{"name": "payments-gw 3.2.0", "id": "../x"}]])
def test_a_missing_or_odd_version_is_rejected(versions: list[dict[str, object]]) -> None:
    jira = Jira(versions)
    with pytest.raises(StepFailed, match="rejected|bad_reply"):
        _releaser(jira).ensure(HEALTHY)
    assert [m for m, _, _ in jira.sent] == ["GET"]


class Snow:
    """One change. A PATCH moves its state, as the Change Management API would."""

    def __init__(self, state: str | None, sys_id: str = "a" * 32) -> None:
        self.state, self.sys_id = state, sys_id
        self.patches: list[tuple[str, dict[str, object]]] = []

    def __call__(self, request: Request) -> bytes:
        if request.get_method() == "GET":
            rows = [] if self.state is None else [{"sys_id": self.sys_id, "state": self.state}]
            return json.dumps({"result": rows}).encode()
        body = json.loads(request.data)  # type: ignore[arg-type]
        self.patches.append((urlsplit(request.full_url).path, body))
        self.state = body["state"]
        return b'{"result": {}}'


def _closer(snow: Snow) -> SnowCloser:
    return SnowCloser(BASE, "writer", "pw", do=snow)


@pytest.mark.parametrize(("record", "code", "note"), [
    (HEALTHY, "successful", "healthy"), (DEGRADED, "successful_issues", "degraded")])
def test_a_change_in_review_is_closed_with_the_code_and_a_fixed_note(
        record: CloseRelease, code: str, note: str) -> None:
    snow = Snow("0")
    assert _closer(snow).ensure(record) == ("done", "change closed")
    [(path, body)] = snow.patches
    assert path == f"/api/sn_chg_rest/change/normal/{'a' * 32}"
    assert body == {"state": "3", "close_code": code,
                    "close_notes": f"Closed by Thalam: the post-release watch was {note} and a "
                                   "person approved."}


def test_a_change_in_implement_is_moved_to_review_first() -> None:
    snow = Snow("-1")
    _closer(snow).ensure(HEALTHY)
    assert [b["state"] for _, b in snow.patches] == ["0", "3"]


def test_a_closed_change_is_left_alone() -> None:
    snow = Snow("3")
    assert _closer(snow).ensure(HEALTHY) == ("already_done", "change closed")
    assert snow.patches == []


@pytest.mark.parametrize("state", [None, "-5", "-4", "-3", "-2", "4"])
def test_a_change_nobody_has_advanced_is_not_touched(state: str | None) -> None:
    snow = Snow(state)
    with pytest.raises(StepFailed, match="rejected"):
        _closer(snow).ensure(HEALTHY)
    assert snow.patches == []


def test_an_odd_sys_id_is_never_put_into_an_address() -> None:
    snow = Snow("0", sys_id="../../table/sys_user")
    with pytest.raises(StepFailed, match="bad_reply"):
        _closer(snow).ensure(HEALTHY)
    assert snow.patches == []
