"""Create one ServiceNow change request, once (SPEC-007-R9), and close it after the watch, once
(SPEC-011-R10). The only code that writes to ServiceNow.

Its own user (SERVICENOW_WRITE_*) can create changes and nothing else. It looks first: a change
whose `correlation_id` is `<component>@<version>` is `already_done`. The body is the fixed
templates of thalam_shared.proposals built from the validated fields (R12).
"""

from __future__ import annotations

import base64
import json
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request

from thalam_shared.proposals import CloseRelease, ReleaseRecords

from thalam_executor.steps import Result, StepFailed
from thalam_executor.transport import Send, call, send

_NUMBER = re.compile(r"CHG[0-9]{7,10}")
_SYS_ID = re.compile(r"[0-9a-f]{32}")
IMPLEMENT, REVIEW, CLOSED = "-1", "0", "3"  # change_request.state
SUFFIX = ".service-now.com"


class _Snow:
    def __init__(self, base_url: str, user: str, password: str, do: Send = send) -> None:
        parts = urlsplit(base_url)
        if parts.scheme != "https" or not (parts.hostname or "").endswith(SUFFIX):
            raise ValueError("SERVICENOW_BASE_URL must be an https .service-now.com address")
        self._base = f"https://{parts.hostname}/api/now/table/change_request"
        self._change = f"https://{parts.hostname}/api/sn_chg_rest/change/normal"
        self._headers = {
            "Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode(),
            "Accept": "application/json", "Content-Type": "application/json"}
        self._do = do

    def _find(self, correlation_id: str, fields: str) -> list[object]:
        query = urlencode({"sysparm_query": f"correlation_id={correlation_id}",
                           "sysparm_fields": fields, "sysparm_limit": "1"})
        found = call(self._do, Request(f"{self._base}?{query}", method="GET",
                                       headers=self._headers))
        rows = found.get("result") if isinstance(found, dict) else None
        if not isinstance(rows, list):
            raise StepFailed("bad_reply")
        return rows


class SnowWriter(_Snow):
    def ensure(self, record: ReleaseRecords) -> tuple[Result, str]:
        if self._find(record.correlation_id, "number"):
            return "already_done", "change exists"
        body = {"correlation_id": record.correlation_id, "type": "normal",
                "short_description": record.change_short_description,
                "justification": record.change_justification}
        made = call(self._do, Request(self._base + "?sysparm_fields=number",
                                      data=json.dumps(body).encode(), method="POST",
                                      headers=self._headers))
        result = made.get("result") if isinstance(made, dict) else None
        number = str(result.get("number", "")) if isinstance(result, dict) else ""
        return "done", number if _NUMBER.fullmatch(number) else "change created"


class SnowCloser(_Snow):
    """Close a change a person has already advanced to Implement or Review (SPEC-011-R10).

    The write account cannot take a new change through assessment and approval, and should not:
    those are people's steps. So anything earlier is `rejected` and tried again later. The close
    goes through the Change Management API; the Table API refuses this account an update."""

    def ensure(self, record: CloseRelease) -> tuple[Result, str]:
        rows = self._find(record.correlation_id, "sys_id,state")
        row = rows[0] if rows and isinstance(rows[0], dict) else None
        if row is None:
            raise StepFailed("rejected")
        state = str(row.get("state", ""))
        if state == CLOSED:
            return "already_done", "change closed"
        if state not in (IMPLEMENT, REVIEW):
            raise StepFailed("rejected")
        sys_id = str(row.get("sys_id", ""))
        if not _SYS_ID.fullmatch(sys_id):
            raise StepFailed("bad_reply")
        if state == IMPLEMENT:
            self._patch(sys_id, {"state": REVIEW})
        verdict = "healthy" if record.call == "healthy" else "degraded"
        self._patch(sys_id, {
            "state": CLOSED, "close_code": record.outcome,
            "close_notes": f"Closed by Thalam: the post-release watch was {verdict} and a person "
                           "approved."})
        return "done", "change closed"

    def _patch(self, sys_id: str, body: dict[str, str]) -> None:
        call(self._do, Request(f"{self._change}/{sys_id}", data=json.dumps(body).encode(),
                               method="PATCH", headers=self._headers))
