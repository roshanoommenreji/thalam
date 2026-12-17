"""What each outcome is called in plain words (SPEC-008-R9, R13).

The chat thread that resumes, the Slack card's last edit and the approver's messages all say the
same thing, from this one table. No word here comes from a person, Slack, Jira or ServiceNow: an
outcome is one of six values the executor wrote, and the release it names is validated first.
"""

from __future__ import annotations

from thalam_shared.proposals import ReleaseRecords

OUTCOME_WORDS = {
    "done": "approved and done: a Jira version and a ServiceNow change were created",
    "denied": "denied: nothing was created",
    "expired": "expired: nobody decided in time, so nothing was done",
    "partial": "approved, but only part was done: see make proposals",
    "failed": "approved, but it failed: see make proposals",
    "refused": "refused by policy: nothing was created",
}


def notice(result: str, component: str, version: str, number: int) -> str:
    """One plain line saying what happened to a proposal. Raises ValueError on anything that is
    not a known outcome, a valid release or a real proposal number."""
    if result not in OUTCOME_WORDS:
        raise ValueError("unknown outcome")
    if number < 1:
        raise ValueError("not a proposal number")
    record = ReleaseRecords(component, version)  # validates both, or raises ValueError
    return f"Proposal {number} for {record.component} {record.version}: {OUTCOME_WORDS[result]}."
