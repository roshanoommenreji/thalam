"""Reading Jira (SPEC-003-R6). GET only; there is no write call to find here (CLAUDE.md rule 3)."""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from typing import IO, Any, Protocol
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel

from thalam_agent.untrusted import adf_to_text

KEY = re.compile(r"[A-Z][A-Z0-9]{1,9}-[0-9]{1,7}")
_CLOUD = re.compile(r"[A-Za-z0-9-]{1,64}")
Send = Callable[[Request], bytes]


class JiraUnavailable(Exception):
    """Jira did not give a usable answer."""


@dataclass(frozen=True)
class Issue:
    key: str
    status: str
    done: bool  # by Jira's status category: "Closed" and "Resolved" are done too
    summary: str  # untrusted
    description: str  # untrusted


class JiraSource(Protocol):
    def issues(self, keys: Sequence[str]) -> dict[str, Issue]: ...


class _Category(BaseModel):
    key: str


class _Status(BaseModel):
    name: str
    statusCategory: _Category | None = None  # Jira's own spelling

    @property
    def done(self) -> bool:
        if self.statusCategory is None:  # the fixture files send only the name
            return self.name == "Done"
        return self.statusCategory.key == "done"


class _Fields(BaseModel):
    summary: str = ""
    status: _Status
    description: Any = None


class _Issue(BaseModel):
    key: str
    fields: _Fields


class _Search(BaseModel):
    issues: list[_Issue]


def _parse(raw: bytes | str) -> dict[str, Issue]:
    return {i.key: Issue(i.key, i.fields.status.name, i.fields.status.done, i.fields.summary,
                         adf_to_text(i.fields.description))
            for i in _Search.model_validate(json.loads(raw)).issues}


class _NoRedirect(HTTPRedirectHandler):
    """A redirect would carry the Authorization header to another host."""

    def redirect_request(self, req: Request, fp: IO[bytes], code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def _send(request: Request) -> bytes:
    with build_opener(_NoRedirect).open(request, timeout=10) as response:
        body: bytes = response.read(2_000_000)
    return body


class LiveJira:
    def __init__(self, cloud_id: str, email: str, token: str, send: Send = _send) -> None:
        if not _CLOUD.fullmatch(cloud_id):
            raise ValueError("JIRA_SANDBOX_CLOUD_ID is not a cloud id")
        self._base = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3"
        self._auth = "Basic " + base64.b64encode(f"{email}:{token}".encode()).decode()
        self._send = send

    def issues(self, keys: Sequence[str]) -> dict[str, Issue]:
        good = [k for k in keys if KEY.fullmatch(k)][:100]
        if not good:
            return {}
        query = urlencode({"jql": f"key in ({','.join(good)})",
                           "fields": "summary,status,description", "maxResults": "100"})
        request = Request(f"{self._base}/search/jql?{query}", method="GET",
                          headers={"Authorization": self._auth, "Accept": "application/json"})
        try:
            return _parse(self._send(request))
        except (OSError, HTTPException, ValueError, RecursionError) as exc:
            # OSError covers URLError, HTTPError and timeouts; HTTPException a reply cut short;
            # ValueError bad JSON and a wrong shape. Not chained: its text can hold the address.
            raise JiraUnavailable(type(exc).__name__) from None


class FileJira:
    """The fixture issues, for tests and evals."""

    def __init__(self, search_file: Path, descriptions: Mapping[str, str] | None = None,
                 summaries: Mapping[str, str] | None = None) -> None:
        found = _parse(search_file.read_text(encoding="utf-8"))
        self._issues = {
            key: Issue(key, i.status, i.done, (summaries or {}).get(key, i.summary),
                       (descriptions or {}).get(key, i.description))
            for key, i in found.items()
        }

    def issues(self, keys: Sequence[str]) -> dict[str, Issue]:
        return {k: self._issues[k] for k in keys if k in self._issues}
