"""The only place the approver touches Slack's Web API (SPEC-008-R8).

`Slack` is what the loop and the click handler need: post a message, edit one. `WebSlack` is the
real thing over slack_sdk; tests use `FakeSlack` (fakes.py). A Slack failure becomes `SlackError`
whose text never carries the token or the response body.

Socket Mode (the click listener) is in __main__.py; it is outbound only, like everything here.
"""

from __future__ import annotations

from typing import Any, Protocol

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError


class SlackError(Exception):
    """Slack refused or could not be reached. The message is a short fixed word, never a token."""


def _why(exc: SlackApiError) -> str:
    """Slack's short error word (`channel_not_found`), never the response body or a token."""
    return str(exc.response.get("error", "error"))[:60]


class Slack(Protocol):
    def post(self, channel: str, blocks: list[dict[str, Any]] | None, text: str,
             thread_ts: str | None = None, broadcast: bool = False) -> str:
        """Post a message and return its `ts`; `broadcast` also shows a reply in the channel."""
        ...

    def update(self, channel: str, ts: str, blocks: list[dict[str, Any]], text: str) -> None: ...

    def whisper(self, channel: str, user: str, text: str) -> None:
        """Show `text` to one person only (an answer to their click)."""
        ...


class WebSlack:
    def __init__(self, client: WebClient) -> None:
        self._client = client

    def post(self, channel: str, blocks: list[dict[str, Any]] | None, text: str,
             thread_ts: str | None = None, broadcast: bool = False) -> str:
        try:
            reply = self._client.chat_postMessage(
                channel=channel, text=text, blocks=blocks, thread_ts=thread_ts,
                reply_broadcast=broadcast if thread_ts else None,
                unfurl_links=False, unfurl_media=False)
        except SlackApiError as exc:
            raise SlackError(f"slack refused the post: {_why(exc)}") from None
        except OSError:
            raise SlackError("slack could not be reached") from None
        ts = reply.get("ts")
        if not isinstance(ts, str):
            raise SlackError("slack gave no message time")
        return ts

    def update(self, channel: str, ts: str, blocks: list[dict[str, Any]], text: str) -> None:
        try:
            self._client.chat_update(channel=channel, ts=ts, text=text, blocks=blocks)
        except SlackApiError as exc:
            raise SlackError(f"slack refused the edit: {_why(exc)}") from None
        except OSError:
            raise SlackError("slack could not be reached") from None

    def whisper(self, channel: str, user: str, text: str) -> None:
        try:
            self._client.chat_postEphemeral(channel=channel, user=user, text=text)
        except SlackApiError as exc:
            raise SlackError(f"slack refused the reply: {_why(exc)}") from None
        except OSError:
            raise SlackError("slack could not be reached") from None
