"""Reading ServiceNow (SPEC-006-R2). GET only; the agent holds the read user (CLAUDE.md rule 3).

One question is asked of the Table API: the change request whose `correlation_id` is
`<component>@<version>`. Both parts are checked against a strict pattern here, so nothing the model
or a person typed can add a second condition to the query.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from http.client import HTTPException
from pathlib import Path
from typing import IO, Any, Protocol
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel, ConfigDict

_COMPONENT = re.compile(r"[a-z0-9-]{1,40}")
_VERSION = re.compile(r"\d{1,9}\.\d{1,9}\.\d{1,9}")
_FIELDS = "number,state,approval,start_date,end_date,risk,type,short_description,justification"
Send = Callable[[Request], bytes]


class ChangeUnavailable(Exception):
    """ServiceNow did not give a usable answer."""


@dataclass(frozen=True)
class Change:
    number: str
    state: str  # a display value such as "Scheduled"; typed by an admin, printed only if plain
    approval: str
    start: str
    end: str
    risk: str
    type: str
    short_description: str  # untrusted
    justification: str  # untrusted


class ChangeSource(Protocol):
    def change(self, component: str, version: str) -> Change | None: ...


class _Row(BaseModel):
    """One change as the Table API sends it; the fixture file adds `_correlation` beside it."""

    model_config = ConfigDict(extra="ignore")
    number: str = ""
    state: str = ""
    approval: str = ""
    start_date: str = ""
    end_date: str = ""
    risk: str = ""
    type: str = ""
    short_description: str = ""
    justification: str = ""


class _Reply(BaseModel):
    result: list[_Row]


def _change(row: _Row) -> Change:
    return Change(row.number, row.state, row.approval, row.start_date, row.end_date, row.risk,
                  row.type, row.short_description, row.justification)


def _parse(raw: bytes | str) -> list[Change]:
    return [_change(row) for row in _Reply.model_validate(json.loads(raw)).result]


class _NoRedirect(HTTPRedirectHandler):
    """A redirect would carry the Authorization header to another host."""

    def redirect_request(self, req: Request, fp: IO[bytes], code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def _send(request: Request) -> bytes:
    with build_opener(_NoRedirect).open(request, timeout=10) as response:
        body: bytes = response.read(1_000_000)
    return body


class LiveServiceNow:
    def __init__(self, base_url: str, user: str, password: str, send: Send = _send) -> None:
        parts = urlsplit(base_url)
        if parts.scheme != "https" or not (parts.hostname or "").endswith(".service-now.com"):
            raise ValueError("SERVICENOW_BASE_URL must be an https .service-now.com address")
        self._base = f"https://{parts.hostname}"
        self._auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
        self._send = send

    def change(self, component: str, version: str) -> Change | None:
        if not (_COMPONENT.fullmatch(component) and _VERSION.fullmatch(version)):
            return None
        query = urlencode({"sysparm_query": f"correlation_id={component}@{version}",
                           "sysparm_fields": _FIELDS, "sysparm_display_value": "true",
                           "sysparm_limit": "5"})
        request = Request(f"{self._base}/api/now/table/change_request?{query}", method="GET",
                          headers={"Authorization": self._auth, "Accept": "application/json"})
        try:
            found = _parse(self._send(request))
        except (OSError, HTTPException, ValueError, RecursionError) as exc:
            # OSError covers URLError, HTTPError and timeouts; HTTPException a reply cut short;
            # ValueError bad JSON and a wrong shape. Not chained: its text can hold the address.
            raise ChangeUnavailable(type(exc).__name__) from None
        return found[0] if found else None


class FileServiceNow:
    """The recorded reply for the fixture company, for tests and evals."""

    def __init__(self, path: Path, short_descriptions: dict[str, str] | None = None) -> None:
        rows = json.loads(path.read_text(encoding="utf-8"))["result"]
        self._changes: dict[str, Change] = {}
        for raw in rows:
            change = _change(_Row.model_validate(raw))
            text = (short_descriptions or {}).get(raw["_correlation"])
            if text is not None:
                change = replace(change, short_description=text)
            self._changes[raw["_correlation"]] = change

    def change(self, component: str, version: str) -> Change | None:
        return self._changes.get(f"{component}@{version}")
