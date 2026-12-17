"""What each outcome is called in plain words (SPEC-008-R9, R13).

The chat thread that resumes, the Slack card's last edit and the approver's messages all say the
same thing, from this one table. No word here comes from a person, Slack, Jira or ServiceNow: an
outcome is one of six values the executor wrote, and the release it names is validated first.
"""

from __future__ import annotations

from thalam_shared.proposals import KIND, KIND_GO, KIND_NO_GO, ReleaseRecords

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


def words_for(kind: str) -> dict[str, str]:
    """The outcome words for a proposal kind. Anything but the two go kinds gets the release
    records words, which is what every proposal before SPEC-009 was."""
    return GO_WORDS if kind in (KIND_GO, KIND_NO_GO) else OUTCOME_WORDS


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
