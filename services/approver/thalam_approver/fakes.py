"""A Slack that records what it was asked and goes nowhere (tests, and the dry parts of the lab)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from thalam_approver.slack_io import SlackError


@dataclass
class FakeSlack:
    posts: list[dict[str, Any]] = field(default_factory=list)
    updates: list[dict[str, Any]] = field(default_factory=list)
    whispers: list[dict[str, str]] = field(default_factory=list)
    fail_posts: bool = False
    fail_updates: bool = False
    _clock: int = 0

    def post(self, channel: str, blocks: list[dict[str, Any]] | None, text: str,
             thread_ts: str | None = None, broadcast: bool = False) -> str:
        if self.fail_posts:
            raise SlackError("slack could not be reached")
        self._clock += 1
        ts = f"1700000000.{self._clock:06d}"
        self.posts.append({"channel": channel, "blocks": blocks, "text": text,
                           "thread_ts": thread_ts, "broadcast": broadcast, "ts": ts})
        return ts

    def update(self, channel: str, ts: str, blocks: list[dict[str, Any]], text: str) -> None:
        if self.fail_updates:
            raise SlackError("slack refused the edit: message_not_found")
        self.updates.append({"channel": channel, "ts": ts, "blocks": blocks, "text": text})

    def whisper(self, channel: str, user: str, text: str) -> None:
        self.whispers.append({"channel": channel, "user": user, "text": text})
