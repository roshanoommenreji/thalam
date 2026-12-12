"""The model behind the agent: one method, so tests can stand in for it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from langchain_ollama import ChatOllama
from ollama import ResponseError


class ModelUnavailable(Exception):
    """The model server is down, or the model is not there."""


@dataclass(frozen=True)
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0


class Model(Protocol):
    name: str
    usage: Usage  # tokens of the most recent `complete`; this program asks one question at a time

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        """The model's reply, which the caller must still validate."""
        ...


class OllamaModel:
    """The local model. `format` holds the reply to the schema, which is not the same as being
    right: callers still validate it."""

    def __init__(self, name: str, base_url: str) -> None:
        self.name = name
        self._base_url = base_url
        self.usage = Usage()

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        self.usage = Usage()
        # reasoning=False: some small models "think" first by default, which costs seconds
        # and adds nothing to a one-line routing reply.
        chat = ChatOllama(model=self.name, base_url=self._base_url, temperature=0, seed=7,
                          reasoning=False, format=schema, client_kwargs={"timeout": 120})
        try:
            message = chat.invoke([("system", system), ("human", user)])
        except (ConnectionError, httpx.HTTPError, ResponseError) as exc:
            raise ModelUnavailable(type(exc).__name__) from exc
        meta: dict[str, Any] = dict(message.usage_metadata or {})
        self.usage = Usage(meta.get("input_tokens", 0), meta.get("output_tokens", 0))
        return message.content if isinstance(message.content, str) else ""
