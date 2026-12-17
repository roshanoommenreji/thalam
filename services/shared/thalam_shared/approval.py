"""Who may approve in Slack, when four-eyes may be off, and the nag timings (SPEC-008-R3, R4, R7).

Everything here is a pure function of strings and numbers, so the approver, `make decide` and the
tests all read the same rules. Nothing takes free text from Slack: the only thing a click
contributes is a Slack user ID, which `Approvers.login_for` looks up and nothing else.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

# A Slack member ID: "U" or "W" then capitals and digits. Only "U" is accepted here, on purpose.
_SLACK_ID = re.compile(r"U[A-Z0-9]{2,20}")
# The identity `proposal.filed_by` holds: an OS login, an email, or an Entra object id. No ":"
# (a chat thread's key is "user:thread"), no spaces, bounded.
_LOGIN = re.compile(r"[A-Za-z0-9_.@-]{1,80}")

REASON_APPROVED = "approved in Slack"
REASON_DENIED = "denied in Slack"
FOUR_EYES_OFF = "four-eyes off"

DEFAULT_REMINDER, DEFAULT_ESCALATE = 15, 30


@dataclass(frozen=True)
class Approvers:
    """The allow-list: Slack user ID -> the identity string `filed_by` uses for that person.

    A malformed list admits nobody and says why (`problem`): one bad pair spoils all of it, because
    a half-read list could quietly drop the person who was meant to be refused."""

    by_id: Mapping[str, str] = field(default_factory=dict)
    problem: str = ""
    # Other identity strings the same person files under (the web chat files under the Entra
    # object id, the terminal under the OS login). Four-eyes treats all of them as one person.
    also: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not self.by_id

    def login_for(self, slack_id: str) -> str | None:
        return self.by_id.get(slack_id)

    def other_identities(self, slack_id: str) -> frozenset[str]:
        return self.also.get(slack_id, frozenset())

    @classmethod
    def parse(cls, raw: str) -> Approvers:
        pairs = [part.strip() for part in raw.split(",") if part.strip()]
        if not pairs:
            return cls(problem="SLACK_APPROVERS is empty, so nobody can approve in Slack")
        found: dict[str, str] = {}
        more: dict[str, frozenset[str]] = {}
        for pair in pairs:
            slack_id, sep, names = pair.partition("=")
            slack_id = slack_id.strip()
            logins = [name.strip() for name in names.split("+")]  # login+other-identity+...
            if (not sep or not _SLACK_ID.fullmatch(slack_id)
                    or not all(_LOGIN.fullmatch(name) for name in logins)):
                return cls(problem="SLACK_APPROVERS is malformed: use U123ABC=login,U456DEF=login"
                                   " (several identities for one person: login+other)")
            if slack_id in found:
                return cls(problem="SLACK_APPROVERS names the same Slack user twice")
            found[slack_id], more[slack_id] = logins[0], frozenset(logins[1:])
        return cls(found, also=more)


def four_eyes_on(*, setting: str, env: str) -> bool:
    """Four-eyes is on unless APPROVAL_FOUR_EYES is `off` AND THALAM_ENV is `local` (or unset).

    Anywhere else the switch is ignored: a solo sandbox may approve its own proposals, a shared
    environment may not."""
    wants_off = setting.strip().lower() == "off"
    # The environment name is compared exactly: "local " or "Local" is not a reason to relax.
    local = env in ("", "local", "LOCAL")
    return not (wants_off and local)


def four_eyes_note(*, setting: str, env: str) -> str:
    """One line for the program's start-up, or "" when nothing is odd."""
    if setting.strip().lower() != "off":
        return ""
    if four_eyes_on(setting=setting, env=env):
        return "APPROVAL_FOUR_EYES=off is ignored here: THALAM_ENV is not local"
    return "four-eyes is off (local environment): a person may decide a proposal they filed"


@dataclass(frozen=True)
class Timings:
    """Minutes after filing: reminder, louder message, expiry.

    Always 0 < reminder < escalate < expire; anything else puts back the defaults for both."""

    reminder: int
    escalate: int
    expire: int

    @classmethod
    def from_values(cls, reminder: str, escalate: str, expire: int) -> Timings:
        if expire < 1:
            raise ValueError("the expiry must be at least one minute")
        fallback = cls(DEFAULT_REMINDER, DEFAULT_ESCALATE, expire)
        if not reminder.strip() and not escalate.strip():
            return fallback
        try:
            r, e = int(reminder), int(escalate)  # one blank and one set is a mistake: fall back
        except ValueError:
            return fallback
        return cls(r, e, expire) if 0 < r < e < expire else fallback


def reason_for(verdict: str, *, same_person_four_eyes_off: bool) -> str:
    """The fixed reason a Slack decision carries. Never text from Slack."""
    base = REASON_APPROVED if verdict == "approve" else REASON_DENIED
    return f"{base}; {FOUR_EYES_OFF}" if same_person_four_eyes_off else base
