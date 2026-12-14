"""Create one ServiceNow change request, once (SPEC-007-R9). The only code that writes to
ServiceNow.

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

from thalam_shared.proposals import ReleaseRecords

from thalam_executor.steps import Result, StepFailed
from thalam_executor.transport import Send, call, send

_NUMBER = re.compile(r"CHG[0-9]{7,10}")
SUFFIX = ".service-now.com"


class SnowWriter:
    def __init__(self, base_url: str, user: str, password: str, do: Send = send) -> None:
        parts = urlsplit(base_url)
        if parts.scheme != "https" or not (parts.hostname or "").endswith(SUFFIX):
            raise ValueError("SERVICENOW_BASE_URL must be an https .service-now.com address")
        self._base = f"https://{parts.hostname}/api/now/table/change_request"
        self._headers = {
            "Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode(),
            "Accept": "application/json", "Content-Type": "application/json"}
        self._do = do

    def ensure(self, record: ReleaseRecords) -> tuple[Result, str]:
        query = urlencode({"sysparm_query": f"correlation_id={record.correlation_id}",
                           "sysparm_fields": "number", "sysparm_limit": "1"})
        found = call(self._do, Request(f"{self._base}?{query}", method="GET",
                                       headers=self._headers))
        rows = found.get("result") if isinstance(found, dict) else None
        if not isinstance(rows, list):
            raise StepFailed("bad_reply")
        if rows:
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
