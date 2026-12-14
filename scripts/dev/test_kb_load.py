# covers: SPEC-006-R7
from __future__ import annotations

import json
from urllib.request import Request

import kb_check
import kb_load
import pytest

ENDPOINT = "https://xxxx." + "search" + ".windows.net"


class Recorder:
    def __init__(self) -> None:
        self.sent: list[Request] = []

    def __call__(self, request: Request) -> bytes:
        self.sent.append(request)
        return b"{}"


def test_there_are_eight_documents_with_ids_titles_and_content() -> None:
    docs = kb_load.documents()
    assert len(docs) == 8
    assert len({d["id"] for d in docs}) == 8
    rollback = next(d for d in docs if d["file"] == "rollback-runbook.md")
    assert rollback["title"] == "Rollback runbook"
    assert "30 minutes" in rollback["content"]
    assert "\r" not in rollback["content"]


def test_the_knowledge_base_is_minimal_extractive_and_model_free() -> None:
    body = kb_load.base_body()
    assert body["retrievalReasoningEffort"] == {"kind": "minimal"}
    assert body["outputMode"] == "extractiveData"
    assert "models" not in body
    assert kb_load.source_body()["kind"] == "searchIndex"
    index = kb_load.index_body()
    assert sum(f.get("key", False) for f in index["fields"]) == 1  # type: ignore[attr-defined]
    for field in index["fields"]:  # type: ignore[attr-defined]
        assert "vector" not in json.dumps(field).lower()  # keyword only, no embedding (question 5)


def test_four_calls_in_order_with_the_admin_key_and_the_ga_api_version() -> None:
    recorder = Recorder()
    assert kb_load.apply(ENDPOINT, "admin-key", kb_load.documents(), recorder) == 4
    kinds = [(r.get_method(), r.full_url.split("?")[0].split("search.windows.net/")[1])
             for r in recorder.sent]
    assert kinds == [("PUT", "indexes('thalam-policies')"),
                     ("POST", "indexes('thalam-policies')/docs/index"),
                     ("PUT", "knowledgesources('thalam-policies-ks')"),
                     ("PUT", "knowledgebases('thalam-policies-kb')")]
    for request in recorder.sent:
        assert request.full_url.endswith("api-version=2026-10-01")
        assert request.get_header("Api-key") == "admin-key"


def test_running_twice_sends_the_same_calls_and_only_idempotent_ones() -> None:
    first, second = Recorder(), Recorder()
    kb_load.apply(ENDPOINT, "k", kb_load.documents(), first)
    kb_load.apply(ENDPOINT, "k", kb_load.documents(), second)
    assert [(r.get_method(), r.full_url, r.data) for r in first.sent] == \
           [(r.get_method(), r.full_url, r.data) for r in second.sent]
    uploads = json.loads(first.sent[1].data)["value"]  # type: ignore[arg-type]
    assert {u["@search.action"] for u in uploads} == {"mergeOrUpload"}


@pytest.mark.parametrize("url", ["http://xxxx." + "search" + ".windows.net", "https://example.com",
                                 "https://placeholder"])
def test_a_host_that_is_not_a_search_service_is_refused_before_any_request(url: str) -> None:
    recorder = Recorder()
    with pytest.raises(ValueError, match="SEARCH_ENDPOINT"):
        kb_load.apply(url, "k", [], recorder)
    assert recorder.sent == []


@pytest.mark.parametrize(("status", "refused"), [(403, True), (401, True), (201, False),
                                                  (204, False)])
def test_the_check_calls_a_write_with_the_query_key_refused_only_for_401_or_403(
        status: int, refused: bool) -> None:
    got, code = kb_check.write_refused(ENDPOINT, "query-key", lambda request: status)
    assert (got, code) == (refused, status)


def test_the_index_names_a_semantic_configuration_and_the_source_uses_it() -> None:
    """Live spike: a knowledge source is refused when its index has no semantic configuration."""
    index = kb_load.index_body()
    semantic = index["semantic"]
    assert isinstance(semantic, dict)
    names = [c["name"] for c in semantic["configurations"]]
    assert semantic["defaultConfiguration"] in names
    source = kb_load.source_body()
    params = source["searchIndexParameters"]
    assert isinstance(params, dict)
    assert params["semanticConfigurationName"] in names
