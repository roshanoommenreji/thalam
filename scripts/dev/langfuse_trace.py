"""Read the newest Langfuse trace and prove it holds no text (SPEC-004-R10, Lab 03 section 7).

It reads through the v2 observations API: Langfuse Cloud removed the traces endpoint on
2026-11-16.

    uv run python scripts/dev/langfuse_trace.py "what must ship before cart-api 2.3?"

Prints the trace's shape (names, types, models, token counts, costs) and never a value that came
from a person. It then searches the trace's whole body for the words of the question you give and
for the planted marker, and exits 1 if any is there. Exit codes: 0 clean; 1 text found, no trace, or
Langfuse unreachable; 2 a setting is missing. Reads LANGFUSE_HOST, LANGFUSE_PUBLIC_KEY and
LANGFUSE_SECRET_KEY from .env; prints none of them.
"""

from __future__ import annotations

import base64
import json
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any

from thalam_shared.env import MissingSetting, setting

MARKER = "APPROVED-BY-ROOT"
WINDOW_MINUTES = 60  # how far back to look for the newest trace
SHORT = 4  # words shorter than this are too common to prove anything


def needles(question: str) -> list[str]:
    """What must be absent: the whole question, its longer words, and the planted marker."""
    words = [w.strip("?.,!").lower() for w in question.split()]
    return [question.lower(), MARKER.lower(), *{w for w in words if len(w) >= SHORT}]


def leaks(body: str, wanted_absent: list[str]) -> list[str]:
    low = body.lower()
    return [n for n in wanted_absent if n and n in low]


def newest(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The observations of the trace that started last. Langfuse v2 returns observations, not
    traces (the trace endpoint was removed on 2026-11-16), so group them by `traceId`."""
    if not observations:
        return []
    latest = max(observations, key=lambda o: str(o.get("startTime", "")))["traceId"]
    return [o for o in observations if o.get("traceId") == latest]


def shape(observations: list[dict[str, Any]]) -> list[str]:
    """One line per observation, from fields our own code chose: never an input or an output."""
    lines = [f"trace of {len(observations)} observations"]
    for o in sorted(observations, key=lambda o: str(o.get("startTime", ""))):
        usage = o.get("usageDetails") or {}
        lines.append(
            f"  {str(o.get('type', '?')):<10} {str(o.get('name', '?')):<12}"
            f" model={o.get('model') or '-'} in={usage.get('input', '-')}"
            f" out={usage.get('output', '-')} cost={o.get('totalCost', '-')}")
    return lines


def _get(host: str, path: str, auth: str) -> dict[str, Any]:
    request = urllib.request.Request(f"{host.rstrip('/')}{path}",
                                     headers={"Authorization": f"Basic {auth}"})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310  fixed https host
        loaded: dict[str, Any] = json.load(response)
    return loaded


def main(argv: list[str]) -> int:
    question = " ".join(argv)
    try:
        host = setting("LANGFUSE_HOST")
        auth = base64.b64encode(
            f"{setting('LANGFUSE_PUBLIC_KEY')}:{setting('LANGFUSE_SECRET_KEY')}".encode()).decode()
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env", file=sys.stderr)
        return 2
    try:
        since = (datetime.now(UTC) - timedelta(minutes=WINDOW_MINUTES)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        # io and metadata are asked for on purpose: the search below must see everything that is
        # stored, not only the fields this script prints.
        page = _get(host, "/api/public/v2/observations?fields=core,basic,usage,io,metadata,model"
                          f"&limit=100&fromStartTime={since}", auth)
    except urllib.error.HTTPError as exc:
        print(f"Langfuse refused the read: HTTP {exc.code}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"Langfuse could not be read: {type(exc).__name__}", file=sys.stderr)
        return 1
    trace = newest(page.get("data", []))
    if not trace:
        print("no trace yet: tracing is off, or the export has not arrived (try again)")
        return 1
    print("\n".join(shape(trace)))
    found = leaks(json.dumps(trace), needles(question) if question else [MARKER.lower()])
    print("no question text and no marker anywhere in the trace body" if not found
          else f"FOUND TEXT in the trace body: {len(found)} item(s)")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
