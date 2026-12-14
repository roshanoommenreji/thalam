"""What a proposal is: two validated fields and fixed words (SPEC-007-R3, R12).

The agent files a proposal and the executor acts on it, and both read this one module, so they
cannot disagree about what a proposal says. Nothing here takes free text. The only inputs are a
component and a version, each held to a strict ASCII pattern (the same pattern the database
checks, models.COMPONENT_CHECK and VERSION_CHECK). Every word that reaches Jira or ServiceNow is a
template in this file, so a Jira description, a commit message or a chat question cannot become
part of a record: untrusted text is data, never instructions (CLAUDE.md rule 4).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# [0-9], not \d: \d also matches digits of other scripts, which the database check would refuse.
COMPONENT = re.compile(r"[a-z0-9-]{1,40}")
VERSION = re.compile(r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}")

KIND = "release_records"
STEP_JIRA = "jira.create_version"
STEP_SNOW = "servicenow.create_change"
STEPS = (STEP_JIRA, STEP_SNOW)  # in this order; each is idempotent on its own


@dataclass(frozen=True)
class ReleaseRecords:
    """One release's two records: a Jira version and a ServiceNow change."""

    component: str
    version: str

    def __post_init__(self) -> None:
        if not COMPONENT.fullmatch(self.component):
            raise ValueError("a component is 1 to 40 of a-z, 0-9 and -")
        if not VERSION.fullmatch(self.version):
            raise ValueError("a version is three numbers joined by dots")

    @property
    def idempotency_key(self) -> str:
        return f"{KIND}:{self.component}@{self.version}"

    @property
    def correlation_id(self) -> str:
        """How the ServiceNow change is found again (the same key SPEC-006 reads by)."""
        return f"{self.component}@{self.version}"

    @property
    def jira_version_name(self) -> str:
        """The name the fixture company and the collector already use: `<component> <version>`."""
        return f"{self.component} {self.version}"

    @property
    def change_short_description(self) -> str:
        return f"{self.component} {self.version} release to production"

    @property
    def change_justification(self) -> str:
        return (f"Release {self.version} of {self.component}, filed by Thalam after a person "
                "approved it. Scope, tests and rollback are tracked in the Jira version.")
