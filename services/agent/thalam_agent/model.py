"""The model behind the agent: one method, so tests can stand in for it."""

from __future__ import annotations

from typing import Any, Protocol


class ModelUnavailable(Exception):
    """The model server is down, or the model is not there."""


class Model(Protocol):
    name: str

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        """The model's reply, which the caller must still validate."""
        ...
