"""A scripted model for tests."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any


class FakeModel:
    name = "fake"

    def __init__(self, replies: Sequence[str] | Callable[[str, str], str]) -> None:
        self._script = replies if callable(replies) else None
        self._replies = [] if callable(replies) else list(replies)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        self.calls.append((system, user))
        if self._script is not None:
            return self._script(system, user)
        return self._replies.pop(0)


def release_keys_from(company: Any) -> Callable[[str, str], list[str]]:
    """The Jira keys of a release, from a company folder instead of Postgres."""

    def keys(component: str, version: str) -> list[str]:
        return [i.jira_key for i in company.items
                if i.component == component and i.version == version]

    return keys
