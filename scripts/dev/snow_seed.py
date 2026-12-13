#!/usr/bin/env python3
"""`make snow-seed`: one change request per fixture release, in the sandbox only (SPEC-006-R5).

This is the one place Thalam writes to ServiceNow before Phase 3's executor exists, and it is kept
out of the agent: it reads `SERVICENOW_SEED_USER` and `SERVICENOW_SEED_PASSWORD`, which no
agent code may mention (`test_agent_has_no_write_names.py`). The changes come from the same
recorded file the tests read, `evals/company/servicenow/changes.json`, so the instance, the tests
and the evals agree.
It is idempotent: a change whose `correlation_id` already exists is left alone.
"""

from __future__ import annotations

import base64
import json
import sys
from collections.abc import Callable
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from thalam_shared.env import MissingSetting, setting

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "evals" / "company" / "servicenow" / "changes.json"
# What the Table API takes from a fixture row. `number` is assigned by ServiceNow, not by us.
BODY_FIELDS = ("state", "approval", "start_date", "end_date", "risk", "type",
               "short_description", "justification")
Send = Callable[[Request], bytes]


def plan(path: Path = FIXTURE) -> list[dict[str, str]]:
    """The POST bodies, one per fixture release, each tied to its release by `correlation_id`."""
    rows = json.loads(path.read_text(encoding="utf-8"))["result"]
    return [{"correlation_id": row["_correlation"], **{f: row[f] for f in BODY_FIELDS}}
            for row in rows]


def _host(base_url: str) -> str:
    parts = urlsplit(base_url)
    if parts.scheme != "https" or not (parts.hostname or "").endswith(".service-now.com"):
        raise ValueError("SERVICENOW_BASE_URL must be an https .service-now.com developer instance")
    return f"https://{parts.hostname}"


def _send(request: Request) -> bytes:
    with urlopen(request, timeout=20) as response:  # noqa: S310 (https checked by _host)
        body: bytes = response.read(1_000_000)
    return body


def apply(base_url: str, user: str, password: str, bodies: list[dict[str, str]],
          send: Send = _send) -> tuple[int, int]:
    """(created, already there). A sandbox only: any other host is refused before a request."""
    base = _host(base_url)
    auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
    headers = {"Authorization": auth, "Accept": "application/json",
               "Content-Type": "application/json"}
    created = existing = 0
    for body in bodies:
        query = urlencode({"sysparm_query": f"correlation_id={body['correlation_id']}",
                           "sysparm_fields": "number", "sysparm_limit": "1"})
        found = json.loads(send(Request(f"{base}/api/now/table/change_request?{query}",
                                        method="GET", headers=headers)))["result"]
        if found:
            existing += 1
            continue
        send(Request(f"{base}/api/now/table/change_request?sysparm_input_display_value=true",
                     data=json.dumps(body).encode(), method="POST", headers=headers))
        created += 1
    return created, existing


def main() -> int:
    try:
        base = setting("SERVICENOW_BASE_URL")
        user, password = setting("SERVICENOW_SEED_USER"), setting("SERVICENOW_SEED_PASSWORD")
        created, existing = apply(base, user, password, plan())
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)")
        return 2
    except (OSError, HTTPException, ValueError) as exc:  # not printed in full: can hold the address
        print(f"ServiceNow did not take the changes: {type(exc).__name__}")
        return 1
    print(f"changes created: {created}, already there: {existing}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
