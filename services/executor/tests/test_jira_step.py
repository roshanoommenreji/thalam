"""The Jira step creates one version in the sandbox project, once (SPEC-007-R9)."""
# covers: SPEC-007-R9, SPEC-007-R12

from __future__ import annotations

import base64
import json
from urllib.request import Request

import pytest
from thalam_executor.jira_write import JiraWriter
from thalam_executor.steps import StepFailed
from thalam_shared.proposals import ReleaseRecords

RECORD = ReleaseRecords("payments-gw", "3.3.0")
CLOUD = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


class Jira:
    """A tiny pretend Jira: remembers requests, holds the versions that exist."""

    def __init__(self, existing: list[str] | None = None) -> None:
        self.versions = list(existing or [])
        self.requests: list[Request] = []

    def __call__(self, request: Request) -> bytes:
        self.requests.append(request)
        if request.get_method() == "GET":
            return json.dumps([{"id": str(i), "name": n}
                               for i, n in enumerate(self.versions)]).encode()
        body = json.loads(request.data)  # type: ignore[arg-type]
        self.versions.append(body["name"])
        return json.dumps({"id": "10042", "name": body["name"]}).encode()


def writer(jira: Jira) -> JiraWriter:
    return JiraWriter(CLOUD, "bot@example.com", "tok", "SHOP", do=jira)


def test_a_missing_version_is_looked_for_then_created() -> None:
    jira = Jira(["other 1.0.0"])
    assert writer(jira).ensure(RECORD) == ("done", "version 10042")
    get, post = jira.requests
    assert (get.get_method(), post.get_method()) == ("GET", "POST")
    assert get.full_url == f"https://api.atlassian.com/ex/jira/{CLOUD}/rest/api/3/project/SHOP/versions"
    assert post.full_url == f"https://api.atlassian.com/ex/jira/{CLOUD}/rest/api/3/version"
    assert jira.versions == ["other 1.0.0", "payments-gw 3.3.0"]


def test_what_is_sent_is_the_fixed_template_and_nothing_else() -> None:
    jira = Jira()
    writer(jira).ensure(RECORD)
    body = json.loads(jira.requests[1].data)  # type: ignore[arg-type]
    assert body == {"name": "payments-gw 3.3.0", "project": "SHOP",
                    "description": "Created by Thalam for payments-gw 3.3.0 after a person "
                                   "approved it."}


def test_a_version_that_exists_is_already_done_and_nothing_is_created() -> None:
    jira = Jira(["payments-gw 3.3.0"])
    assert writer(jira).ensure(RECORD) == ("already_done", "version exists")
    assert [r.get_method() for r in jira.requests] == ["GET"]


def test_running_it_twice_creates_one_version() -> None:
    jira = Jira()
    first, second = writer(jira).ensure(RECORD), writer(jira).ensure(RECORD)
    assert (first[0], second[0]) == ("done", "already_done")
    assert jira.versions == ["payments-gw 3.3.0"]


def test_the_bot_account_signs_the_request() -> None:
    jira = Jira()
    writer(jira).ensure(RECORD)
    auth = jira.requests[0].get_header("Authorization")
    assert auth == "Basic " + base64.b64encode(b"bot@example.com:tok").decode()


@pytest.mark.parametrize("bad", ["", "shop", "SHOP-1", "S", "SHOP; DROP", "A" * 11])
def test_a_project_key_must_look_like_one(bad: str) -> None:
    with pytest.raises(ValueError, match="JIRA_WRITE_PROJECT"):
        JiraWriter(CLOUD, "bot@example.com", "tok", bad)


def test_a_reply_of_the_wrong_shape_is_a_failed_step_not_a_crash() -> None:
    with pytest.raises(StepFailed) as failed:
        JiraWriter(CLOUD, "b@example.com", "t", "SHOP", do=lambda r: b'{"not": "a list"}'
                   ).ensure(RECORD)
    assert failed.value.detail == "bad_reply"
