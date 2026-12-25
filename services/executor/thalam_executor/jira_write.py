"""Create one Jira version, once (SPEC-007-R9). The only code that writes to Jira.

It uses its own bot account and token (JIRA_WRITE_*), which can create versions in one sandbox
project and nothing else. It looks first: a version of that name in the project is `already_done`
and no second one is created.
"""

from __future__ import annotations

import base64
import json
import re
from datetime import date
from urllib.request import Request

from thalam_shared.proposals import CloseRelease, PublishNotes, ReleaseRecords

from thalam_executor.steps import Result, StepFailed
from thalam_executor.transport import Send, call, send

_CLOUD = re.compile(r"[A-Za-z0-9-]{1,64}")
_PROJECT = re.compile(r"[A-Z][A-Z0-9]{1,9}")
_ID = re.compile(r"[0-9]{1,12}")
HOST = "api.atlassian.com"


class _Jira:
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

    def _versions(self) -> list[object]:
        found = call(self._do, Request(f"{self._base}/project/{self._project}/versions",
                                       method="GET", headers=self._headers))
        if not isinstance(found, list):
            raise StepFailed("bad_reply")
        return found


class JiraWriter(_Jira):
    def ensure(self, record: ReleaseRecords) -> tuple[Result, str]:
        name = record.jira_version_name
        existing = self._versions()
        if any(isinstance(v, dict) and v.get("name") == name for v in existing):
            return "already_done", "version exists"
        # Built from the validated fields and one fixed sentence: no outside text (R12).
        body = {"name": name, "project": self._project,
                "description": f"Created by Thalam for {name} after a person approved it."}
        made = call(self._do, Request(f"{self._base}/version", data=json.dumps(body).encode(),
                                      method="POST", headers=self._headers))
        number = str(made.get("id", "")) if isinstance(made, dict) else ""
        return "done", f"version {number}" if _ID.fullmatch(number) else "version created"


class JiraReleaser(_Jira):
    """Mark the release's version released, once (SPEC-011-R10)."""

    def ensure(self, record: CloseRelease) -> tuple[Result, str]:
        name = record.jira_version_name
        found = next((v for v in self._versions()
                      if isinstance(v, dict) and v.get("name") == name), None)
        if found is None:
            raise StepFailed("rejected")  # nothing to release: Thalam never made this version
        if found.get("released") is True:
            return "already_done", "version released"
        number = str(found.get("id", ""))
        if not _ID.fullmatch(number):
            raise StepFailed("bad_reply")
        body = {"released": True, "releaseDate": date.today().isoformat()}
        call(self._do, Request(f"{self._base}/version/{number}", data=json.dumps(body).encode(),
                               method="PUT", headers=self._headers))
        return "done", f"version {number}"


class JiraPublisher(_Jira):
    """Write the approved customer notes to the version's description, once (SPEC-023-R3).

    The text is built by `notes_description` from stored lines, never from a request. A version that
    already holds exactly this text is `already_done`; a missing version is rejected, because Thalam
    never makes a version here: the create step did."""

    def ensure(self, record: PublishNotes, description: str) -> tuple[Result, str]:
        name = record.jira_version_name
        found = next((v for v in self._versions()
                      if isinstance(v, dict) and v.get("name") == name), None)
        if found is None:
            raise StepFailed("rejected")
        if found.get("description") == description:
            return "already_done", "notes already published"
        number = str(found.get("id", ""))
        if not _ID.fullmatch(number):
            raise StepFailed("bad_reply")
        call(self._do, Request(f"{self._base}/version/{number}",
                               data=json.dumps({"description": description}).encode(),
                               method="PUT", headers=self._headers))
        return "done", f"version {number}"
