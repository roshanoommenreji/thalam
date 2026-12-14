"""Create one Jira version, once (SPEC-007-R9). The only code that writes to Jira.

It uses its own bot account and token (JIRA_WRITE_*), which can create versions in one sandbox
project and nothing else. It looks first: a version of that name in the project is `already_done`
and no second one is created.
"""

from __future__ import annotations

import base64
import json
import re
from urllib.request import Request

from thalam_shared.proposals import ReleaseRecords

from thalam_executor.steps import Result, StepFailed
from thalam_executor.transport import Send, call, send

_CLOUD = re.compile(r"[A-Za-z0-9-]{1,64}")
_PROJECT = re.compile(r"[A-Z][A-Z0-9]{1,9}")
_ID = re.compile(r"[0-9]{1,12}")
HOST = "api.atlassian.com"


class JiraWriter:
    def __init__(self, cloud_id: str, email: str, token: str, project: str,
                 do: Send = send) -> None:
        if not _CLOUD.fullmatch(cloud_id):
            raise ValueError("JIRA_SANDBOX_CLOUD_ID is not a cloud id")
        if not _PROJECT.fullmatch(project):
            raise ValueError("JIRA_WRITE_PROJECT is not a Jira project key")
        self._base = f"https://{HOST}/ex/jira/{cloud_id}/rest/api/3"
        self._project = project
        self._headers = {
            "Authorization": "Basic " + base64.b64encode(f"{email}:{token}".encode()).decode(),
            "Accept": "application/json", "Content-Type": "application/json"}
        self._do = do

    def ensure(self, record: ReleaseRecords) -> tuple[Result, str]:
        name = record.jira_version_name
        existing = call(self._do, Request(f"{self._base}/project/{self._project}/versions",
                                          method="GET", headers=self._headers))
        if not isinstance(existing, list):
            raise StepFailed("bad_reply")
        if any(isinstance(v, dict) and v.get("name") == name for v in existing):
            return "already_done", "version exists"
        # Built from the validated fields and one fixed sentence: no outside text (R12).
        body = {"name": name, "project": self._project,
                "description": f"Created by Thalam for {name} after a person approved it."}
        made = call(self._do, Request(f"{self._base}/version", data=json.dumps(body).encode(),
                                      method="POST", headers=self._headers))
        number = str(made.get("id", "")) if isinstance(made, dict) else ""
        return "done", f"version {number}" if _ID.fullmatch(number) else "version created"
