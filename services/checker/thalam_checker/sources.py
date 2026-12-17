"""Scope and change, read from Jira and ServiceNow by the agent's read-only clients (SPEC-009-R5).

The checker holds no write key to either: `JiraSource.issues` and `ChangeSource.change` are GET-only
and already time out at 10 s. Whatever they cannot answer comes back as `None`, which a check reads
as `unknown`, never as a pass. Only keys, numbers and counts leave this module: a Jira summary, a
description, a change's short description or justification is written by people and is dropped here
(CLAUDE.md rule 4).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from thalam_agent.jira import JiraSource, JiraUnavailable
from thalam_agent.servicenow import ChangeSource, ChangeUnavailable

from thalam_checker.model import pointer

_DAY = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?: \d{2}:\d{2}:\d{2})?")


def scope(keys: Sequence[str], jira: JiraSource | None) -> tuple[int | None, str]:
    """(issues still open, the first open key). `None` when Jira cannot say or nothing is recorded.

    An issue Jira does not return counts as open: "we cannot see it" is not "it is finished"."""
    if jira is None or not keys:
        return None, ""
    ordered = sorted(keys)
    try:
        found = jira.issues(ordered)
    except JiraUnavailable:
        return None, ""
    still_open = [k for k in ordered if k not in found or not found[k].done]
    return len(still_open), pointer(still_open[0]) if still_open else ""


@dataclass(frozen=True)
class ChangeFacts:
    state: str | None  # "approved" | "not_approved" | "none" | None (unknown)
    number: str
    in_window: bool | None


UNKNOWN = ChangeFacts(None, "", None)


def _day(text: str) -> date | None:
    found = _DAY.fullmatch(text.strip())
    if found is None:
        return None
    try:
        return date(int(found.group(1)), int(found.group(2)), int(found.group(3)))
    except ValueError:
        return None


def change(snow: ChangeSource | None, component: str, version: str,
           planned: tuple[date, date] | None) -> ChangeFacts:
    """Is the release's change approved, and does its window hold the planned day or days?"""
    if snow is None:
        return UNKNOWN
    try:
        found = snow.change(component, version)
    except ChangeUnavailable:
        return UNKNOWN
    if found is None:
        return ChangeFacts("none", "", None)
    state = "approved" if found.approval.strip().lower() == "approved" else "not_approved"
    start, end = _day(found.start), _day(found.end)
    inside: bool | None = None
    if planned is not None and start is not None and end is not None:
        inside = start <= planned[0] and planned[1] <= end
    return ChangeFacts(state, pointer(found.number), inside)
