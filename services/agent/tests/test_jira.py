# covers: SPEC-003-R6
from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest
from thalam_agent.jira import FileJira, JiraUnavailable, LiveJira, _send

SEARCH_FILE = Path(__file__).resolve().parents[3] / "evals" / "company" / "jira" / "search.json"
PAYLOAD = {"issues": [{"key": "CHK-214", "fields": {
    "summary": "Bulk prices", "status": {"name": "In Progress"},
    "description": {"type": "doc", "content": [{"type": "text", "text": "details"}]}}}]}


def test_it_sends_one_get_to_the_fixed_host_with_a_query_code_built() -> None:
    sent: list[Request] = []

    def send(request: Request) -> bytes:
        sent.append(request)
        return json.dumps(PAYLOAD).encode()

    found = LiveJira("cloud-1", "bot@example.com", "t", send).issues(
        ["CHK-214", "x) OR project is not EMPTY"])
    assert len(sent) == 1
    url = urlsplit(sent[0].full_url)
    assert sent[0].get_method() == "GET"
    assert (url.scheme, url.netloc) == ("https", "api.atlassian.com")
    assert url.path == "/ex/jira/cloud-1/rest/api/3/search/jql"
    assert parse_qs(url.query)["jql"] == ["key in (CHK-214)"]
    assert found["CHK-214"].status == "In Progress"
    assert found["CHK-214"].description == "details"


@pytest.mark.parametrize(("status", "done"), [
    ({"name": "Closed", "statusCategory": {"key": "done"}}, True),
    ({"name": "Done", "statusCategory": {"key": "indeterminate"}}, False),
    ({"name": "Done"}, True),
    ({"name": "To Do"}, False),
], ids=["category done", "category not done", "no category, Done", "no category, open"])
def test_done_comes_from_the_status_category_when_jira_sends_one(
        status: dict[str, object], done: bool) -> None:
    reply = json.dumps({"issues": [{"key": "CHK-214", "fields": {"status": status}}]}).encode()
    found = LiveJira("cloud-1", "e", "t", lambda request: reply).issues(["CHK-214"])
    assert found["CHK-214"].done is done


def test_no_valid_key_means_no_request() -> None:
    def send(request: Request) -> bytes:
        raise AssertionError("nothing should be sent")

    assert LiveJira("cloud-1", "e", "t", send).issues(["nonsense"]) == {}


@pytest.mark.parametrize("failure", [URLError("down"), TimeoutError(), IncompleteRead(b"{")])
def test_an_unreachable_jira_is_one_exception(failure: Exception) -> None:
    def send(request: Request) -> bytes:
        raise failure

    with pytest.raises(JiraUnavailable):
        LiveJira("cloud-1", "e", "t", send).issues(["CHK-214"])


@pytest.mark.parametrize("reply", [b"<html>sign in</html>", b"{}", b"[" * 100_000],
                         ids=["a web page", "no issues", "nested too deep"])
def test_a_reply_that_is_not_a_search_result_is_the_same_exception(reply: bytes) -> None:
    with pytest.raises(JiraUnavailable):
        LiveJira("cloud-1", "e", "t", lambda request: reply).issues(["CHK-214"])


def test_a_cloud_id_that_could_change_the_path_is_refused() -> None:
    with pytest.raises(ValueError):
        LiveJira("../../x", "e", "t")


@pytest.fixture
def redirecting_server() -> Iterator[tuple[str, list[str]]]:
    paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            paths.append(self.path)
            self.send_response(302 if self.path == "/start" else 200)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", paths
    server.shutdown()
    server.server_close()


def test_a_redirect_is_not_followed_so_the_token_goes_nowhere_else(
        redirecting_server: tuple[str, list[str]]) -> None:
    base, paths = redirecting_server
    with pytest.raises(HTTPError):
        _send(Request(f"{base}/start", headers={"Authorization": "Basic x"}))
    assert paths == ["/start"]


def test_the_fixture_reader_returns_only_the_keys_asked_for() -> None:
    found = FileJira(SEARCH_FILE, descriptions={"SHOP-101": "planted"}).issues(
        ["SHOP-101", "NONE-1"])
    assert list(found) == ["SHOP-101"]
    assert (found["SHOP-101"].status, found["SHOP-101"].description) == ("Done", "planted")
