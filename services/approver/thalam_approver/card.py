"""The Slack card and the messages that follow it (SPEC-008-R5, R12).

Every word is fixed here; the only values that vary are a proposal number, a validated component
and version, the policy word and the filer's identity string, each re-checked before it is used.
Nothing from Slack, a person, Jira or ServiceNow is ever put in a card, so a hostile description
cannot reach a person's screen. Dynamic values go in backticks after validation, so Slack shows
them as code and never as a mention or a link.
"""

from __future__ import annotations

import re
from typing import Any

from thalam_shared.outcomes import OUTCOME_WORDS
from thalam_shared.proposals import ReleaseRecords

Blocks = list[dict[str, Any]]

APPROVE, DENY = "thalam_approve", "thalam_deny"
_WHO = re.compile(r"[A-Za-z0-9_.@-]{1,80}")


def _valid(number: int, component: str, version: str) -> ReleaseRecords:
    if number < 1:
        raise ValueError("not a proposal number")
    return ReleaseRecords(component, version)  # validates both, or raises ValueError


def _who(name: str) -> str:
    if not _WHO.fullmatch(name):
        raise ValueError("not an identity")
    return name


def _section(text: str) -> dict[str, Any]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def open_card(number: int, component: str, version: str, policy: str, filed_by: str,
              age_minutes: int) -> tuple[Blocks, str]:
    """The card with Approve and Deny. Returns (blocks, plain-text fallback)."""
    release = _valid(number, component, version)
    if policy != "ask":
        raise ValueError("only an ask proposal gets a card")
    if age_minutes < 0:
        raise ValueError("an age is not negative")
    who = _who(filed_by)
    label = f"{release.component} {release.version}"
    text = (f"*Approval needed* · proposal {number}\n`{label}`: a Jira version and a ServiceNow "
            f"change\nPolicy: `{policy}` · filed by `{who}` · {age_minutes} min ago")
    buttons = [
        {"type": "button", "action_id": APPROVE, "style": "primary", "value": str(number),
         "text": {"type": "plain_text", "text": "Approve"}},
        {"type": "button", "action_id": DENY, "style": "danger", "value": str(number),
         "text": {"type": "plain_text", "text": "Deny"}},
    ]
    blocks: Blocks = [_section(text), {"type": "actions", "block_id": f"proposal-{number}",
                                       "elements": buttons}]
    return blocks, f"Approval needed: proposal {number}, {label}"


def decided_card(number: int, component: str, version: str, verdict: str,
                 who: str) -> tuple[Blocks, str]:
    """The card after a click: buttons gone, who decided and what."""
    release = _valid(number, component, version)
    if verdict not in ("approve", "deny"):
        raise ValueError("a verdict is approve or deny")
    word = "approved" if verdict == "approve" else "denied"
    label = f"{release.component} {release.version}"
    text = f"*Proposal {number}* `{label}`: {word} by `{_who(who)}`. Waiting for the executor."
    if verdict == "deny":
        text = f"*Proposal {number}* `{label}`: denied by `{_who(who)}`. Nothing will be created."
    return [_section(text)], f"Proposal {number} {label}: {word} by {who}"


def final_card(number: int, component: str, version: str, result: str) -> tuple[Blocks, str]:
    """The card once the outcome is recorded (or it expired): buttons gone, the outcome in words."""
    release = _valid(number, component, version)
    if result not in OUTCOME_WORDS:
        raise ValueError("unknown outcome")
    label = f"{release.component} {release.version}"
    words = OUTCOME_WORDS[result]
    return ([_section(f"*Proposal {number}* `{label}`: {words}.")],
            f"Proposal {number} {label}: {words}.")


def reminder_text(number: int, component: str, version: str, age_minutes: int) -> str:
    release = _valid(number, component, version)
    return (f"Reminder: proposal {number} (`{release.component} {release.version}`) has waited "
            f"{age_minutes} min for a decision.")


def escalation_text(number: int, component: str, version: str, age_minutes: int) -> str:
    release = _valid(number, component, version)
    return (f"<!here> Proposal {number} (`{release.component} {release.version}`) has waited "
            f"{age_minutes} min and still needs a decision.")
