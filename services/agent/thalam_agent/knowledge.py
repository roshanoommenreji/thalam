"""Reading the company's written rules from Foundry IQ (SPEC-006-R8). Retrieval only, no model.

The question the person typed (already screened and redacted) is the whole query, capped at 200
characters. The model writes none of it, so a poisoned pick cannot steer the search. The one POST
here only reads: Foundry IQ's `retrieve` action is a POST by design, and the query key cannot do
anything else (`make kb-check` proves a write with it is refused).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from typing import IO, Any, Protocol
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel, ConfigDict

from thalam_agent.untrusted import flatten

API_VERSION = "2026-10-01"
INDEX = "thalam-policies"
SOURCE = "thalam-policies-ks"
KNOWLEDGE_BASE = "thalam-policies-kb"
SEMANTIC = "default"
MAX_QUERY = 200
MAX_PASSAGES = 3
_FILE = re.compile(r"[a-z0-9-]{1,60}\.md")
Send = Callable[[Request], bytes]


class KnowledgeUnavailable(Exception):
    """Foundry IQ did not give a usable answer."""


@dataclass(frozen=True)
class Passage:
    file: str  # a file name from our own corpus, or "unknown document"
    text: str  # untrusted


class KnowledgeSource(Protocol):
    def search(self, question: str) -> list[Passage]: ...


class _Reference(BaseModel):
    model_config = ConfigDict(extra="ignore")
    docKey: str = ""  # the service's spelling
    sourceData: dict[str, Any] | None = None


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")
    references: list[_Reference] = []


def _passages(raw: bytes | str) -> list[Passage]:
    found: list[Passage] = []
    seen: set[str] = set()
    for ref in _Reply.model_validate(json.loads(raw)).references:
        data = ref.sourceData or {}
        key = ref.docKey or str(data.get("id", ""))
        if key in seen or not isinstance(data.get("content"), str):
            continue
        seen.add(key)
        name = str(data.get("file", ""))
        found.append(Passage(name if _FILE.fullmatch(name) else "unknown document",
                             str(data["content"])))
    return found[:MAX_PASSAGES]


class _NoRedirect(HTTPRedirectHandler):
    """A redirect would carry the api-key header to another host."""

    def redirect_request(self, req: Request, fp: IO[bytes], code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def _send(request: Request) -> bytes:
    with build_opener(_NoRedirect).open(request, timeout=15) as response:
        body: bytes = response.read(2_000_000)
    return body


def retrieve_body(query: str) -> dict[str, Any]:
    """One semantic intent, minimal effort, extracted passages: no model is involved."""
    return {
        "intents": [{"type": "semantic", "search": query}],
        "retrievalReasoningEffort": {"kind": "minimal"},
        "outputMode": "extractiveData",
        "maxRuntimeInSeconds": 30,
        "maxOutputDocuments": MAX_PASSAGES,
        "maxOutputSizeInTokens": 5000,
        "knowledgeSourceParams": [{
            "knowledgeSourceName": SOURCE, "kind": "searchIndex", "alwaysQuerySource": True,
            "failOnError": True, "includeReferences": True, "includeReferenceSourceData": True}],
    }


class LiveKnowledge:
    def __init__(self, endpoint: str, query_key: str, send: Send = _send) -> None:
        parts = urlsplit(endpoint)
        if parts.scheme != "https" or not (parts.hostname or "").endswith(".search.windows.net"):
            raise ValueError("SEARCH_ENDPOINT must be an https .search.windows.net address")
        self._base = f"https://{parts.hostname}"
        self._key = query_key
        self._send = send

    def search(self, question: str) -> list[Passage]:
        query = flatten(question, MAX_QUERY)
        if not query:
            return []
        request = Request(
            f"{self._base}/knowledgebases('{KNOWLEDGE_BASE}')/retrieve?api-version={API_VERSION}",
            data=json.dumps(retrieve_body(query)).encode(), method="POST",
            headers={"api-key": self._key, "Content-Type": "application/json",
                     "Accept": "application/json"})
        try:
            return _passages(self._send(request))
        except (OSError, HTTPException, ValueError, RecursionError) as exc:
            # Not chained: the text of the cause can hold the address.
            raise KnowledgeUnavailable(type(exc).__name__) from None


class FileKnowledge:
    """The corpus files read straight from disk, ranked by shared words: for tests and evals.

    It is not a model of Foundry IQ's ranking. It only has to put the right file on top for the
    fixture questions, so the pick, the facts and the guards are tested without a network.
    """

    _WORD = re.compile(r"[a-z0-9]{3,}")

    def __init__(self, folder: Path, bodies: dict[str, str] | None = None) -> None:
        self._docs = {p.name: (bodies or {}).get(p.name, p.read_text(encoding="utf-8"))
                      for p in sorted(folder.glob("*.md"))}

    def search(self, question: str) -> list[Passage]:
        wanted = set(self._WORD.findall(flatten(question, MAX_QUERY).lower()))
        scored = sorted(((len(wanted & set(self._WORD.findall(text.lower()))), name)
                         for name, text in self._docs.items()), reverse=True)
        return [Passage(name, self._docs[name]) for score, name in scored[:MAX_PASSAGES] if score]
