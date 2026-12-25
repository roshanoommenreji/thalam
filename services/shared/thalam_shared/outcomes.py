"""What each outcome is called in plain words (SPEC-008-R9, R13).

The chat thread that resumes, the Slack card's last edit and the approver's messages all say the
same thing, from this one table. No word here comes from a person, Slack, Jira or ServiceNow: an
outcome is one of six values the executor wrote, and the release it names is validated first.
"""

from __future__ import annotations

from thalam_shared.proposals import (
    KIND,
    KIND_CLOSE,
    KIND_CLOSE_ISSUES,
    KIND_GO,
    KIND_NO_GO,
    KIND_PUBLISH,
    ReleaseRecords,
)

OUTCOME_WORDS = {
    "done": "approved and done: a Jira version and a ServiceNow change were created",
    "denied": "denied: nothing was created",
    "expired": "expired: nobody decided in time, so nothing was done",
    "partial": "approved, but only part was done: see make proposals",
    "failed": "approved, but it failed: see make proposals",
    "refused": "refused by policy: nothing was created",
}


# A go or no-go proposal records a decision and creates nothing, so its words say that.
GO_WORDS = {
    "done": "approved and recorded: nothing was released or changed",
    "denied": "denied: nothing was recorded",
    "expired": "expired: nobody decided in time, so nothing was recorded",
    "partial": "approved, but only part was done: see make proposals",
    "failed": "approved, but it failed: see make proposals",
    "refused": "refused by policy: nothing was recorded",
}


# Closing a release after the watch (SPEC-011): healthy, and degraded.
CLOSE_WORDS = {
    "done": "approved and done: the change was closed as successful and the Jira version released",
    "denied": "denied: nothing was closed",
    "expired": "expired: nobody decided in time, so nothing was closed",
    "partial": "approved, but only part was done: see make proposals",
    "failed": "approved, but it failed: see make proposals",
    "refused": "refused by policy: nothing was closed",
}
ISSUES_WORDS = CLOSE_WORDS | {
    "done": "approved and done: the change was closed as successful with issues; rolling back is "
            "for a person to do",
}


# Publishing a stored draft's customer notes (SPEC-023): it writes one Jira field and nothing else.
PUBLISH_WORDS = {
    "done": "approved and done: the customer notes were written to the Jira version",
    "denied": "denied: nothing was published",
    "expired": "expired: nobody decided in time, so nothing was published",
    "partial": "approved, but only part was done: see make proposals",
    "failed": "approved, but it failed: see make proposals",
    "refused": "refused: the draft changed or went stale, or policy said no; nothing was published",
}


def words_for(kind: str) -> dict[str, str]:
    """The outcome words for a proposal kind. A kind with no table of its own gets the release
    records words, which is what every proposal before SPEC-009 was."""
    tables = {KIND_GO: GO_WORDS, KIND_NO_GO: GO_WORDS, KIND_CLOSE: CLOSE_WORDS,
              KIND_CLOSE_ISSUES: ISSUES_WORDS, KIND_PUBLISH: PUBLISH_WORDS}
    return tables.get(kind, OUTCOME_WORDS)


def notice(result: str, component: str, version: str, number: int, kind: str = KIND) -> str:
    """One plain line saying what happened to a proposal. Raises ValueError on anything that is
    not a known outcome, a valid release or a real proposal number."""
    words = words_for(kind)
    if result not in words:
        raise ValueError("unknown outcome")
    if number < 1:
        raise ValueError("not a proposal number")
    record = ReleaseRecords(component, version)  # validates both, or raises ValueError
    return f"Proposal {number} for {record.component} {record.version}: {words[result]}."
