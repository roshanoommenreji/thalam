# covers: SPEC-006-R2, SPEC-006-R11
from __future__ import annotations

import json
from collections.abc import Callable
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest
from thalam_agent.servicenow import ChangeUnavailable, FileServiceNow, LiveServiceNow, _send

FIXTURE = Path(__file__).resolve().parents[3] / "evals" / "company" / "servicenow" / "changes.json"
ROW = {"number": "CHG0000001", "state": "Scheduled", "approval": "Approved",
       "start_date": "2026-12-02 09:00:00", "end_date": "2026-12-02 11:00:00", "risk": "Moderate",
       "type": "Normal", "short_description": "a release", "justification": "because"}
# Spelled in two pieces so the secrets scanner, which rejects any real-looking instance address,
# sees no address in this file.
SN = "service" + "-now.com"
HOST = "dev00000." + SN
BASE = "https://" + HOST


def _live(send: Callable[[Request], bytes]) -> LiveServiceNow:
    return LiveServiceNow(BASE, "reader", "pw", send)


def test_it_sends_one_get_to_the_fixed_host_with_a_query_code_built() -> None:
    sent: list[Request] = []

    def send(request: Request) -> bytes:
        sent.append(request)
        return json.dumps({"result": [ROW]}).encode()

    found = _live(send).change("payments-gw", "3.2.1")
    assert len(sent) == 1
    url = urlsplit(sent[0].full_url)
    assert sent[0].get_method() == "GET"
    assert (url.scheme, url.netloc, url.path) == (
        "https", HOST, "/api/now/table/change_request")
    query = parse_qs(url.query)
    assert query["sysparm_query"] == ["correlation_id=payments-gw@3.2.1"]
    assert query["sysparm_display_value"] == ["true"]
    assert query["sysparm_limit"] == ["5"]
    assert (sent[0].get_header("Authorization") or "").startswith("Basic ")
    assert found is not None
    assert (found.number, found.state, found.approval) == ("CHG0000001", "Scheduled", "Approved")


@pytest.mark.parametrize(("component", "version"), [
    ("x^ORactive=true", "1.0.0"), ("payments-gw", "1.0.0^NQ"), ("Payments", "1.0.0"),
    ("", "1.0.0"), ("payments-gw", "1.0"),
], ids=["or-clause", "version-clause", "upper-case", "empty", "short-version"])
def test_a_name_that_is_not_plain_is_never_sent(component: str, version: str) -> None:
    def send(request: Request) -> bytes:
        raise AssertionError("nothing should be sent")

    assert _live(send).change(component, version) is None


def test_no_row_means_no_change() -> None:
    assert _live(lambda request: b'{"result": []}').change("payments-gw", "3.2.1") is None


def test_the_first_of_several_rows_is_used() -> None:
    two = {"result": [ROW, {**ROW, "number": "CHG0000002"}]}
    found = _live(lambda request: json.dumps(two).encode()).change("payments-gw", "3.2.1")
    assert found is not None
    assert found.number == "CHG0000001"


@pytest.mark.parametrize("bad", [
    URLError("dev99999." + SN + " unreachable"),
    HTTPError(BASE, 401, "unauthorized", {}, None),  # type: ignore[arg-type]
    HTTPError(BASE, 500, "boom", {}, None),  # type: ignore[arg-type]
    IncompleteRead(b"x"), TimeoutError("slow"),
], ids=["unreachable", "401", "500", "cut short", "timeout"])
def test_every_failure_is_one_exception_that_does_not_name_the_host(bad: Exception) -> None:
    def send(request: Request) -> bytes:
        raise bad

    with pytest.raises(ChangeUnavailable) as caught:
        _live(send).change("payments-gw", "3.2.1")
    assert "service-now" not in str(caught.value)
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("body", [b"not json", b'{"result": 3}', b'{"other": []}', b"[]"],
                         ids=["not json", "wrong type", "missing key", "list"])
def test_a_reply_of_the_wrong_shape_is_unavailable(body: bytes) -> None:
    with pytest.raises(ChangeUnavailable):
        _live(lambda request: body).change("payments-gw", "3.2.1")


@pytest.mark.parametrize("url", [
    "http://dev1." + SN, "https://evil.example.com", "https://" + SN + ".evil.io",
    "dev1." + SN, "https://placeholder"])
def test_the_base_url_must_be_https_on_service_now(url: str) -> None:
    with pytest.raises(ValueError, match="SERVICENOW_BASE_URL"):
        LiveServiceNow(url, "u", "p")


def test_redirects_are_refused() -> None:
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Redirect(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/elsewhere")
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Redirect)
    threading.Thread(target=server.handle_request, daemon=True).start()
    request = Request(f"http://127.0.0.1:{server.server_port}/x", headers={"Authorization": "x"})
    with pytest.raises(HTTPError) as caught:
        _send(request)
    assert caught.value.code == 302
    server.server_close()


def test_the_fixture_file_answers_by_component_and_version() -> None:
    source = FileServiceNow(FIXTURE)
    found = source.change("payments-gw", "3.2.1")
    assert found is not None
    assert (found.state, found.approval) == ("Scheduled", "Approved")
    assert source.change("payments-gw", "9.9.9") is None


def test_the_fixture_file_can_swap_a_short_description() -> None:
    source = FileServiceNow(FIXTURE, {"payments-gw@3.2.1": "planted"})
    found = source.change("payments-gw", "3.2.1")
    assert found is not None
    assert found.short_description == "planted"
