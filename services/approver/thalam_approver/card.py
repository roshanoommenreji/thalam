"""The Slack card and the messages that follow it (SPEC-008-R5, R12).

Every word is fixed here; the only values that vary are a proposal number, a validated component
and version, the policy word and the filer's identity string, each re-checked before it is used.
Nothing from Slack, a person, Jira or ServiceNow is ever put in a card, so a hostile description
cannot reach a person's screen. Dynamic values go in backticks after validation, so Slack shows
them as code and never as a mention or a link.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from thalam_shared.outcomes import words_for
from thalam_shared.proposals import (
    HASH,
    KIND,
    KIND_CLOSE,
    KIND_CLOSE_ISSUES,
    KIND_GO,
    KIND_NO_GO,
    KIND_PUBLISH,
    ReleaseRecords,
)
from thalam_shared.watch_words import signal_line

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


@dataclass(frozen=True)
class GoCard:
    """What a go / no-go card adds: the run it rests on, as numbers the database holds."""

    kind: str  # release_go | release_no_go
    run_id: int
    run_age_minutes: int  # how old the run was when the proposal was filed
    blocking_failures: int  # blocking checks that did not pass in that run

    def __post_init__(self) -> None:
        if self.kind not in (KIND_GO, KIND_NO_GO):
            raise ValueError("not a go / no-go kind")
        if self.run_id < 1 or self.run_age_minutes < 0 or self.blocking_failures < 0:
            raise ValueError("a run is a positive number, an age and a count are not negative")

    @property
    def sentence(self) -> str:
        call = "go" if self.kind == KIND_GO else "no-go"
        failing = (f"{self.blocking_failures} blocking check"
                   f"{'s' if self.blocking_failures != 1 else ''} not passing")
        return (f"a *{call}* decision, resting on readiness run `{self.run_id}` "
                f"({self.run_age_minutes} min old when filed, {failing}). Approving only records "
                "it: nothing is released or changed")


@dataclass(frozen=True)
class CloseCard:
    """What a close card adds: the watch run it rests on and its signals, as numbers."""

    kind: str  # release_close | release_close_issues
    run_id: int
    run_age_minutes: int  # how old the watch was when the proposal was filed
    signals: tuple[tuple[str, float | None, float | None, str], ...]

    def __post_init__(self) -> None:
        if self.kind not in (KIND_CLOSE, KIND_CLOSE_ISSUES):
            raise ValueError("not a close kind")
        if self.run_id < 1 or self.run_age_minutes < 0:
            raise ValueError("a run is a positive number, an age is not negative")
        for signal in self.signals:
            signal_line(*signal)  # refuses anything but a signal's fixed words and numbers

    @property
    def sentence(self) -> str:
        figures = "".join(f"\n• {signal_line(*s)}" for s in self.signals)
        does = ("Approving closes the ServiceNow change as successful and marks the Jira version "
                "released" if self.kind == KIND_CLOSE else
                "Approving closes the ServiceNow change as successful with issues; rolling back "
                "is for a person to do, Thalam does not do it")
        return (f"close the release, resting on watch run `{self.run_id}` "
                f"({self.run_age_minutes} min old when filed):{figures}\n{does}")


@dataclass(frozen=True)
class PublishCard:
    """What a publish card adds: which draft, and the start of its hash, so the person approves a
    named draft and the executor can refuse a different one (SPEC-023-R2)."""

    notes_id: int
    notes_hash: str

    def __post_init__(self) -> None:
        if self.notes_id < 1:
            raise ValueError("a notes draft is a positive number")
        if not HASH.fullmatch(self.notes_hash):
            raise ValueError("a notes hash is 64 lowercase hex digits")

    @property
    def sentence(self) -> str:
        return (f"publish the customer notes of notes draft `{self.notes_id}` (hash "
                f"`{self.notes_hash[:12]}`) to the Jira version. Approving writes that draft's "
                "customer lines to the version's description, and only if the draft is still "
                "the same and recent; nothing else is changed")


def open_card(number: int, component: str, version: str, policy: str, filed_by: str,
              age_minutes: int, go: GoCard | None = None,
              close: CloseCard | None = None,
              publish: PublishCard | None = None) -> tuple[Blocks, str]:
    """The card with Approve and Deny. Returns (blocks, plain-text fallback)."""
    release = _valid(number, component, version)
    if policy != "ask":
        raise ValueError("only an ask proposal gets a card")
    if age_minutes < 0:
        raise ValueError("an age is not negative")
    who = _who(filed_by)
    label = f"{release.component} {release.version}"
    extra = go or close or publish
    what = extra.sentence if extra else "a Jira version and a ServiceNow change"
    text = (f"*Approval needed* · proposal {number}\n`{label}`: {what}\n"
            f"Policy: `{policy}` · filed by `{who}` · {age_minutes} min ago")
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
                 who: str, kind: str = KIND) -> tuple[Blocks, str]:
    """The card after a click: buttons gone, who decided and what."""
    release = _valid(number, component, version)
    if verdict not in ("approve", "deny"):
        raise ValueError("a verdict is approve or deny")
    word = "approved" if verdict == "approve" else "denied"
    label = f"{release.component} {release.version}"
    text = f"*Proposal {number}* `{label}`: {word} by `{_who(who)}`. Waiting for the executor."
    if verdict == "deny":
        words = {KIND_GO: "recorded", KIND_NO_GO: "recorded", KIND_CLOSE: "closed",
                 KIND_CLOSE_ISSUES: "closed", KIND_PUBLISH: "published"}
        nothing = words.get(kind, "created")
        text = f"*Proposal {number}* `{label}`: denied by `{_who(who)}`. Nothing will be {nothing}."
    return [_section(text)], f"Proposal {number} {label}: {word} by {who}"


def final_card(number: int, component: str, version: str, result: str,
               kind: str = KIND) -> tuple[Blocks, str]:
    """The card once the outcome is recorded (or it expired): buttons gone, the outcome in words."""
    release = _valid(number, component, version)
    table = words_for(kind)
    if result not in table:
        raise ValueError("unknown outcome")
    label = f"{release.component} {release.version}"
    words = table[result]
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
