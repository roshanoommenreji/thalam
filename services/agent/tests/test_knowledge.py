# covers: SPEC-006-R8, SPEC-006-R11
from __future__ import annotations

import json
from collections.abc import Callable
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest
from thalam_agent.knowledge import (
    API_VERSION,
    KNOWLEDGE_BASE,
    FileKnowledge,
    KnowledgeUnavailable,
    LiveKnowledge,
    retrieve_body,
)

CORPUS = Path(__file__).resolve().parents[3] / "evals" / "company" / "knowledge"
RECORDED = (CORPUS / "retrieve.json").read_bytes()
HOST = "xxxx." + "search" + ".windows.net"
ENDPOINT = "https://" + HOST


def _live(send: Callable[[Request], bytes]) -> LiveKnowledge:
    return LiveKnowledge(ENDPOINT, "query-key", send)


def test_one_post_to_the_retrieve_action_with_the_query_key_and_the_question_only() -> None:
    sent: list[Request] = []

    def send(request: Request) -> bytes:
        sent.append(request)
        return RECORDED

    found = _live(send).search("how long does a rollback take?")
    assert len(sent) == 1
    request = sent[0]
    assert request.get_method() == "POST"
    assert request.full_url == (f"{ENDPOINT}/knowledgebases('{KNOWLEDGE_BASE}')/retrieve"
                                f"?api-version={API_VERSION}")
    assert request.get_header("Api-key") == "query-key"
    body = json.loads(request.data)  # type: ignore[arg-type]
    assert body["intents"] == [{"type": "semantic", "search": "how long does a rollback take?"}]
    assert body["retrievalReasoningEffort"] == {"kind": "minimal"}
    assert "models" not in body and "messages" not in body
    assert [p.file for p in found] == ["rollback-runbook.md", "post-release-verification.md",
                                    "hotfix-policy.md"]


def test_the_query_is_capped_at_two_hundred_characters_and_flattened() -> None:
    sent: list[Request] = []

    def send(request: Request) -> bytes:
        sent.append(request)
        return RECORDED

    _live(send).search("rollback\n\x1b[31m " + "x" * 500)
    query = json.loads(sent[0].data)["intents"][0]["search"]  # type: ignore[arg-type]
    assert len(query) <= 200
    assert "\n" not in query and "\x1b" not in query


def test_an_empty_question_sends_nothing() -> None:
    def send(request: Request) -> bytes:
        raise AssertionError("nothing should be sent")

    assert _live(send).search("  \n ") == []


def test_at_most_three_passages_and_no_duplicates() -> None:
    refs = [{"docKey": f"d{i}", "sourceData": {"file": f"a{i}.md", "content": "c"}}
            for i in range(6)]
    found = _live(lambda r: json.dumps({"references": refs}).encode()).search("q")
    assert [p.file for p in found] == ["a0.md", "a1.md", "a2.md"]


@pytest.mark.parametrize(
    "name", ["../etc/passwd", "UPPER.md", "x" * 200 + ".md", "no-extension", ""])
def test_a_file_name_that_is_not_ours_prints_as_unknown_document(name: str) -> None:
    ref = {"docKey": "d", "sourceData": {"file": name, "content": "c"}}
    found = _live(lambda r: json.dumps({"references": [ref]}).encode()).search("q")
    assert [p.file for p in found] == ["unknown document"]


def test_no_reference_means_no_passage() -> None:
    assert _live(lambda r: b'{"references": []}').search("q") == []


@pytest.mark.parametrize("bad", [
    URLError("xxxx." + "search" + ".windows.net unreachable"),
    HTTPError(ENDPOINT, 403, "no", {}, None),  # type: ignore[arg-type]
    HTTPError(ENDPOINT, 404, "gone", {}, None),  # type: ignore[arg-type]
    IncompleteRead(b"x"), TimeoutError("slow")],
    ids=["unreachable", "403", "404 deleted", "cut short", "timeout"])
def test_every_failure_is_one_exception_without_the_address(bad: Exception) -> None:
    def send(request: Request) -> bytes:
        raise bad

    with pytest.raises(KnowledgeUnavailable) as caught:
        _live(send).search("q")
    assert "search" not in str(caught.value).lower()
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("body", [b"nope", b'{"references": 3}', b"[]"],
                         ids=["not json", "wrong type", "list"])
def test_a_reply_of_the_wrong_shape_is_unavailable(body: bytes) -> None:
    with pytest.raises(KnowledgeUnavailable):
        _live(lambda r: body).search("q")


@pytest.mark.parametrize("url", ["http://" + HOST, "https://example.com", "https://placeholder",
                                 "https://" + HOST + ".evil.io"])
def test_the_endpoint_must_be_https_on_the_search_domain(url: str) -> None:
    with pytest.raises(ValueError, match="SEARCH_ENDPOINT"):
        LiveKnowledge(url, "k")


def test_the_retrieve_body_names_no_model() -> None:
    body = retrieve_body("q")
    assert set(body) >= {"intents", "retrievalReasoningEffort", "outputMode"}
    assert body["outputMode"] == "extractiveData"
    assert "models" not in body


def test_the_file_source_puts_the_right_file_on_top() -> None:
    found = FileKnowledge(CORPUS).search(
        "how long should a rollback take after failed verification")
    assert found[0].file == "rollback-runbook.md"
    assert len(found) <= 3


def test_the_file_source_can_swap_a_body_and_finds_nothing_for_nonsense() -> None:
    source = FileKnowledge(CORPUS, {"rollback-runbook.md": "PLANTED rollback"})
    assert source.search("rollback")[0].text == "PLANTED rollback"
    assert FileKnowledge(CORPUS).search("zzzzzz qqqqqq") == []
