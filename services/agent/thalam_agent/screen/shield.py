"""A second opinion on injection: Azure AI Content Safety Prompt Shields (SPEC-024-R1, R2, R5).

It sits beside the local DeBERTa check. The screen blocks if either flags a question. It is one
HTTPS call that classifies text and writes nothing, so it is not a write path (CLAUDE.md rule 3).
Only the question, after PII and secrets were redacted, is sent. It is a cloud service that can
be down, slow or at its cap, so it fails *open to the local check*, never to "clean": the screen
records the shield as unavailable and DeBERTa alone decides (R2).

The free tier stops at 5,000 text records a month and never bills. A record is up to 1,000
characters; `MONTHLY_LIMIT` stops calls at 1,500, well under that, so chat and evals cannot
empty it."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

API = "/contentsafety/text:shieldPrompt?api-version=2024-09-01"
TIMEOUT_S = 2.0
RECORD_CHARS = 1000
MONTHLY_LIMIT = 1500
MAX_CHARS = 10_000  # the service's own limit for one prompt


class ShieldUnavailable(Exception):
    """Down, slow, over our cap, or refused: the screen carries on with DeBERTa alone."""


# post(url, headers, body, timeout) -> (status, response text). Injected so tests make no call.
Post = Callable[[str, dict[str, str], bytes, float], tuple[int, str]]


def _month(now: float) -> str:
    return time.strftime("%Y-%m", time.gmtime(now))


class ShieldScorer:
    def __init__(self, endpoint: str, key: str, post: Post, *, limit: int = MONTHLY_LIMIT,
                 clock: Callable[[], float] = time.time) -> None:
        if not endpoint.startswith("https://"):
            raise ValueError("the shield endpoint must be https")
        self._url = endpoint.rstrip("/") + API
        self._key, self._post, self._limit, self._clock = key, post, limit, clock
        self._month, self._used = _month(clock()), 0

    @property
    def used(self) -> int:
        return self._used

    def _charge(self, text: str) -> None:
        month = _month(self._clock())
        if month != self._month:
            self._month, self._used = month, 0
        records = max(1, -(-len(text) // RECORD_CHARS))
        if self._used + records > self._limit:
            raise ShieldUnavailable("monthly limit")
        self._used += records

    def score(self, text: str) -> float:
        """1.0 if the service says an attack was detected, else 0.0."""
        text = text[:MAX_CHARS]
        self._charge(text)
        body = json.dumps({"userPrompt": text, "documents": []}).encode()
        headers = {"Ocp-Apim-Subscription-Key": self._key, "Content-Type": "application/json"}
        try:
            status, reply = self._post(self._url, headers, body, TIMEOUT_S)
        except Exception as exc:  # timeout, DNS, TLS: the type only
            raise ShieldUnavailable(type(exc).__name__) from exc
        if status != 200:
            raise ShieldUnavailable(f"http {status}")
        try:
            data: Any = json.loads(reply)
            return 1.0 if data["userPromptAnalysis"]["attackDetected"] is True else 0.0
        except (ValueError, KeyError, TypeError) as exc:
            raise ShieldUnavailable("bad reply") from exc


def urllib_post(url: str, headers: dict[str, str], body: bytes, timeout: float
                ) -> tuple[int, str]:
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 https only
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
