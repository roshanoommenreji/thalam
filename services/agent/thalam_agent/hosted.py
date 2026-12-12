"""Claude on Microsoft Foundry, for the pick step only (SPEC-004-R7).

It sends the question and the component names and nothing else: the prompt is built by `pick`,
which never sees Jira text (SPEC-003-R3). The reply is forced into one tool whose input schema is
the menu, then parsed and checked here and again by `pick`. Anything else is "unavailable", and the
router uses the local model.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from thalam_agent.menu import Pick
from thalam_agent.model import ModelUnavailable, Usage

TOOL = "route"
MAX_TOKENS = 200
TIMEOUT_SECONDS = 5


class HostedUnavailable(ModelUnavailable):
    """The hosted pick cannot be used; the message is a short reason from this file's vocabulary.

    A kind of `ModelUnavailable`, so the recorder writes a failed row for it like any other model
    that did not answer; only the router catches this one by name and falls back."""


class HostedModel:
    def __init__(self, client: Any, deployment: str) -> None:
        self._client = client
        self.name = deployment
        self.usage = Usage()

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        import anthropic  # only when hosted is on: a local-only run never loads the SDK

        self.usage = Usage()  # a failed call must not leave the last call's tokens behind
        try:
            message = self._client.messages.create(
                model=self.name,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                tools=[
                    {
                        "name": TOOL,
                        "description": "Choose the one lookup that answers it.",
                        "input_schema": schema,
                    }
                ],
                tool_choice={"type": "tool", "name": TOOL},
            )
        except anthropic.APIStatusError as exc:
            raise HostedUnavailable(_reason(exc.status_code)) from None
        except anthropic.APITimeoutError:
            raise HostedUnavailable("timeout") from None
        except anthropic.APIConnectionError:
            raise HostedUnavailable("unreachable") from None
        # Tokens are billed even when the reply is useless, so count them before checking it.
        self.usage = Usage(message.usage.input_tokens, message.usage.output_tokens)
        block = next((b for b in message.content if b.type == "tool_use" and b.name == TOOL), None)
        if block is None:
            raise HostedUnavailable("unusable reply")
        raw = json.dumps(block.input)
        try:
            Pick.model_validate_json(raw)
        except ValidationError:
            raise HostedUnavailable("unusable reply") from None
        return raw


def _reason(status: int) -> str:
    if status == 404:
        return "parked"
    if status == 429:
        return "rate limited"
    if status in (401, 403):
        return "not authorised"
    return "server error" if status >= 500 else f"refused ({status})"


def make_hosted(resource: str, key: str, deployment: str) -> HostedModel:
    """The only place the SDK client is built: no redirects, no retries, five seconds."""
    from anthropic import AnthropicFoundry, DefaultHttpxClient

    http = DefaultHttpxClient(follow_redirects=False)
    return HostedModel(
        AnthropicFoundry(
            api_key=key,
            resource=resource,
            http_client=http,
            max_retries=0,
            timeout=TIMEOUT_SECONDS,
        ),
        deployment,
    )
