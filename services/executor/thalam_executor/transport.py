"""The one way the executor talks to the outside: HTTPS, no redirects, short timeouts.

Both writers share this, so the rules are in one place and one test (SPEC-007-R11): the host is
checked before any request, a redirect is refused (it would carry the Authorization header to
another host), a reply is read up to a cap, and every failure becomes a StepFailed word, chained
to nothing, because an exception's text can hold an address or a response body.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from http.client import HTTPException
from typing import IO, Any
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from thalam_executor.steps import StepFailed

Send = Callable[[Request], bytes]
MAX_REPLY = 1_000_000
TIMEOUT_SECONDS = 20


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: IO[bytes], code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def send(request: Request) -> bytes:
    with build_opener(_NoRedirect).open(request, timeout=TIMEOUT_SECONDS) as response:
        body: bytes = response.read(MAX_REPLY)
    return body


def call(do: Send, request: Request) -> Any:
    """Send, and parse the JSON reply. Raises StepFailed with a word, never with the reply."""
    try:
        raw = do(request)
        return json.loads(raw) if raw else {}
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise StepFailed("unauthorized") from None
        raise StepFailed("server_error" if exc.code >= 500 else "rejected") from None
    except (OSError, HTTPException):
        raise StepFailed("unreachable") from None
    except (ValueError, RecursionError):
        raise StepFailed("bad_reply") from None
