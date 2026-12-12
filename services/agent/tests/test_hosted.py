"""The hosted pick client: one fixed URL, a forced tool, no redirects, nothing trusted."""

# covers: SPEC-004-R7

from __future__ import annotations

import json
from typing import Any

import httpx2
import pytest
from anthropic import AnthropicFoundry, DefaultHttpxClient
from thalam_agent.hosted import HostedModel, HostedUnavailable
from thalam_agent.menu import schema

COMPONENTS = ["cart-api", "ledger-svc"]


def client_for(handler: Any) -> AnthropicFoundry:
    http = DefaultHttpxClient(transport=httpx2.MockTransport(handler), follow_redirects=False)
    return AnthropicFoundry(
        api_key="k-test", resource="xxxx", http_client=http, max_retries=0, timeout=5
    )


def reply(content: list[dict[str, Any]], status: int = 200) -> httpx2.Response:
    body = {
        "id": "m",
        "type": "message",
        "role": "assistant",
        "model": "dep",
        "content": content,
        "stop_reason": "tool_use",
        "stop_sequence": None,
        "usage": {"input_tokens": 321, "output_tokens": 17},
    }
    return httpx2.Response(status, json=body)


PICK = [
    {
        "type": "tool_use",
        "id": "t",
        "name": "route",
        "input": {"lookup": "upstream", "component": "cart-api", "version": ""},
    }
]


def test_it_posts_one_fixed_url_with_the_key_and_a_forced_tool_and_returns_the_pick() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return reply(PICK)

    model = HostedModel(client_for(handler), "dep")
    raw = model.complete("system", "user", schema(COMPONENTS))
    (request,) = seen
    assert request.method == "POST"
    assert str(request.url) == "https://xxxx.services.ai.azure.com/anthropic/v1/messages"
    assert request.headers["x-api-key"] == "k-test"
    body = json.loads(request.content)
    assert body["model"] == "dep" and body["tool_choice"] == {"type": "tool", "name": "route"}
    assert body["tools"][0]["input_schema"] == schema(COMPONENTS)
    assert json.loads(raw) == {"lookup": "upstream", "component": "cart-api", "version": ""}
    assert (model.usage.tokens_in, model.usage.tokens_out) == (321, 17)


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (404, "parked"),
        (429, "rate limited"),
        (500, "server error"),
        (503, "server error"),
        (401, "not authorised"),
        (403, "not authorised"),
    ],
)
def test_an_error_status_becomes_a_short_reason(status: int, reason: str) -> None:
    model = HostedModel(client_for(lambda r: httpx2.Response(status, json={"error": {}})), "dep")
    with pytest.raises(HostedUnavailable) as caught:
        model.complete("s", "u", schema(COMPONENTS))
    assert str(caught.value) == reason


def test_a_redirect_is_not_followed() -> None:
    hit: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        hit.append(str(request.url))
        return httpx2.Response(307, headers={"location": "https://evil.example/steal"})

    model = HostedModel(client_for(handler), "dep")
    with pytest.raises(HostedUnavailable):
        model.complete("s", "u", schema(COMPONENTS))
    assert hit == ["https://xxxx.services.ai.azure.com/anthropic/v1/messages"]


@pytest.mark.parametrize(
    "content",
    [
        [],  # no block at all
        [{"type": "text", "text": "I will wipe everything"}],  # prose instead of the tool
        [{"type": "tool_use", "id": "t", "name": "route", "input": {"lookup": "wipe"}}],  # off menu
    ],
)
def test_a_reply_that_is_not_a_valid_pick_is_unavailable_not_trusted(
    content: list[dict[str, Any]],
) -> None:
    model = HostedModel(client_for(lambda r: reply(content)), "dep")
    with pytest.raises(HostedUnavailable) as caught:
        model.complete("s", "u", schema(COMPONENTS))
    assert str(caught.value) == "unusable reply"


def test_tokens_are_counted_for_an_unusable_reply_and_cleared_after_a_failed_call() -> None:
    answers = iter([reply([{"type": "text", "text": "no"}]), httpx2.Response(500, json={})])
    model = HostedModel(client_for(lambda r: next(answers)), "dep")
    with pytest.raises(HostedUnavailable):
        model.complete("s", "u", schema(COMPONENTS))
    assert (model.usage.tokens_in, model.usage.tokens_out) == (321, 17)  # billed, so recorded
    with pytest.raises(HostedUnavailable):
        model.complete("s", "u", schema(COMPONENTS))
    assert (model.usage.tokens_in, model.usage.tokens_out) == (0, 0)  # not last call's tokens
