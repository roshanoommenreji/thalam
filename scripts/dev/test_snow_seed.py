# covers: SPEC-006-R5
from __future__ import annotations

import json
from urllib.request import Request

import pytest
import snow_seed

HOST = "https://dev00000." + "service" + "-now.com"


def test_one_body_per_fixture_change_tied_by_correlation_id() -> None:
    bodies = snow_seed.plan()
    assert len(bodies) == 11
    ids = [b["correlation_id"] for b in bodies]
    assert len(set(ids)) == 11
    assert "payments-gw@3.2.1" in ids
    for body in bodies:
        component, _, version = body["correlation_id"].partition("@")
        assert body["short_description"].startswith(f"{component} {version}")
        assert "number" not in body and "_correlation" not in body


def test_the_plan_has_one_disagreement_each_way() -> None:
    by_id = {b["correlation_id"]: b for b in snow_seed.plan()}
    assert by_id["payments-gw@3.2.1"]["approval"] == "Approved"  # the graph has not recorded it
    assert by_id["ledger-svc@4.2.0"]["approval"] == "Requested"  # the graph records approval


class Recorder:
    def __init__(self, existing: set[str]) -> None:
        self.existing, self.sent = existing, []  # type: set[str], list[Request]

    def __call__(self, request: Request) -> bytes:
        self.sent.append(request)
        if request.get_method() == "GET":
            tail = request.full_url.split("correlation_id%3D")[1]
            wanted = tail.split("&")[0].replace("%40", "@")
            return json.dumps({"result": [{"number": "CHG1"}] if wanted in self.existing
                               else []}).encode()
        return b"{}"


def test_it_creates_what_is_missing_and_leaves_what_exists() -> None:
    recorder = Recorder({"payments-gw@3.2.1"})
    created, existing = snow_seed.apply(HOST, "u", "p", snow_seed.plan(), recorder)
    assert (created, existing) == (10, 1)
    posts = [r for r in recorder.sent if r.get_method() == "POST"]
    assert len(posts) == 10
    assert all(r.full_url.startswith(HOST + "/api/now/table/change_request") for r in posts)


def test_running_twice_creates_nothing_the_second_time() -> None:
    everything = {b["correlation_id"] for b in snow_seed.plan()}
    recorder = Recorder(everything)
    assert snow_seed.apply(HOST, "u", "p", snow_seed.plan(), recorder) == (0, 11)
    assert not [r for r in recorder.sent if r.get_method() == "POST"]


@pytest.mark.parametrize("url", ["http://dev1." + "service" + "-now.com", "https://example.com",
                                 "https://placeholder"])
def test_a_host_that_is_not_a_developer_instance_is_refused_before_any_request(url: str) -> None:
    def never(request: Request) -> bytes:
        raise AssertionError("no request may be made")

    with pytest.raises(ValueError, match="SERVICENOW_BASE_URL"):
        snow_seed.apply(url, "u", "p", snow_seed.plan(), never)
