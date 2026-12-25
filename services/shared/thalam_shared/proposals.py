"""What a proposal is: two validated fields and fixed words (SPEC-007-R3, R12).

The agent files a proposal and the executor acts on it, and both read this one module, so they
cannot disagree about what a proposal says. Nothing here takes free text. The only inputs are a
component and a version, each held to a strict ASCII pattern (the same pattern the database
checks, models.COMPONENT_CHECK and VERSION_CHECK). Every word that reaches Jira or ServiceNow is a
template in this file, so a Jira description, a commit message or a chat question cannot become
part of a record: untrusted text is data, never instructions (CLAUDE.md rule 4).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import ClassVar

from thalam_shared.env import MissingSetting, setting

# [0-9], not \d: \d also matches digits of other scripts, which the database check would refuse.
COMPONENT = re.compile(r"[a-z0-9-]{1,40}")
VERSION = re.compile(r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}")
HASH = re.compile(r"[0-9a-f]{64}")

KIND = "release_records"
KIND_GO, KIND_NO_GO = "release_go", "release_no_go"
STEP_JIRA = "jira.create_version"
STEP_SNOW = "servicenow.create_change"
STEP_GO = "go.record"  # SPEC-009: records a go or no-go; writes nothing outside Postgres
STEPS = (STEP_JIRA, STEP_SNOW)  # in this order; each is idempotent on its own
# SPEC-011: closing a release that is out, after the watch.
KIND_CLOSE, KIND_CLOSE_ISSUES = "release_close", "release_close_issues"
STEP_RELEASE, STEP_CLOSE = "jira.release_version", "servicenow.close_change"
STEP_ROLLBACK = "rollback.recommend"  # recorded only: a person rolls back, never Thalam
# SPEC-023: the customer notes of a stored draft, written to the Jira version's description.
KIND_PUBLISH, STEP_PUBLISH = "publish_notes", "jira.publish_notes"
MAX_DESCRIPTION_BYTES = 4000  # Jira allows 16,384 bytes (third-party spec); stay well inside it
MAX_NOTE_LINE = 400  # the database's CHECK on release_note_line.text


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

    kind: ClassVar[str] = KIND
    check_run_id: ClassVar[int | None] = None  # release records rest on no readiness run
    watch_run_id: ClassVar[int | None] = None
    notes_id: ClassVar[int | None] = None
    notes_hash: ClassVar[str | None] = None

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


@dataclass(frozen=True)
class GoNoGo:
    """A person-approved record that a release is, or is not, ready (SPEC-009-R9).

    It cites one readiness run. The agent chooses neither the call nor the run: both come from the
    latest stored run (a clean run makes a go, anything else a no-go), so a model cannot ask for a
    "go" the gate did not give."""

    component: str
    version: str
    call: str  # "go" | "no-go"
    check_run_id: int
    watch_run_id: ClassVar[int | None] = None
    notes_id: ClassVar[int | None] = None
    notes_hash: ClassVar[str | None] = None

    def __post_init__(self) -> None:
        if not COMPONENT.fullmatch(self.component):
            raise ValueError("a component is 1 to 40 of a-z, 0-9 and -")
        if not VERSION.fullmatch(self.version):
            raise ValueError("a version is three numbers joined by dots")
        if self.call not in ("go", "no-go"):
            raise ValueError("a call is go or no-go")
        if self.check_run_id < 1:
            raise ValueError("a readiness run is a positive number")

    @property
    def kind(self) -> str:
        return KIND_GO if self.call == "go" else KIND_NO_GO

    @property
    def idempotency_key(self) -> str:
        # Per run, not per release: a go refused on a failing run must not block the go that a
        # fixed release earns on its next run. The same run asked twice is still one proposal.
        return f"{self.kind}:{self.component}@{self.version}:run{self.check_run_id}"

    @property
    def label(self) -> str:
        return f"{self.component} {self.version}"


@dataclass(frozen=True)
class CloseRelease:
    """Close the records of a release the watch has judged (SPEC-011-R7). The call and the run both
    come from the stored watch run: nobody, model or person, chooses "healthy"."""

    component: str
    version: str
    call: str  # "healthy" | "degraded"
    watch_run_id: int

    check_run_id: ClassVar[int | None] = None
    notes_id: ClassVar[int | None] = None
    notes_hash: ClassVar[str | None] = None

    def __post_init__(self) -> None:
        if not COMPONENT.fullmatch(self.component):
            raise ValueError("a component is 1 to 40 of a-z, 0-9 and -")
        if not VERSION.fullmatch(self.version):
            raise ValueError("a version is three numbers joined by dots")
        if self.call not in ("healthy", "degraded"):
            raise ValueError("a close is for a healthy or a degraded watch")
        if self.watch_run_id < 1:
            raise ValueError("a watch run is a positive number")

    @property
    def kind(self) -> str:
        return KIND_CLOSE if self.call == "healthy" else KIND_CLOSE_ISSUES

    @property
    def steps(self) -> tuple[str, str]:
        # Healthy: the change first. It is the write most likely to be refused (a person must have
        # advanced it), and then nothing at all has happened.
        return ((STEP_CLOSE, STEP_RELEASE) if self.call == "healthy"
                else (STEP_ROLLBACK, STEP_CLOSE))

    @property
    def outcome(self) -> str:
        """ServiceNow's close code."""
        return "successful" if self.call == "healthy" else "successful_issues"

    @property
    def idempotency_key(self) -> str:
        return f"{self.kind}:{self.component}@{self.version}:watch{self.watch_run_id}"

    @property
    def correlation_id(self) -> str:
        return f"{self.component}@{self.version}"

    @property
    def jira_version_name(self) -> str:
        return f"{self.component} {self.version}"


@dataclass(frozen=True)
class PublishNotes:
    """Publish one stored draft's customer notes (SPEC-023-R1). The draft is named by its number:
    a draft is never edited, a new one is a new row, so the executor can tell the draft that was
    approved from a newer one (R2). Nothing here takes the notes' text."""

    component: str
    version: str
    notes_id: int
    notes_hash: str  # sha256 of the customer lines it was filed for (notes_hash())

    kind: ClassVar[str] = KIND_PUBLISH
    check_run_id: ClassVar[int | None] = None
    watch_run_id: ClassVar[int | None] = None

    def __post_init__(self) -> None:
        if not COMPONENT.fullmatch(self.component):
            raise ValueError("a component is 1 to 40 of a-z, 0-9 and -")
        if not VERSION.fullmatch(self.version):
            raise ValueError("a version is three numbers joined by dots")
        if self.notes_id < 1:
            raise ValueError("a notes draft is a positive number")
        if not HASH.fullmatch(self.notes_hash):
            raise ValueError("a notes hash is 64 lowercase hex digits")

    @property
    def idempotency_key(self) -> str:
        # Per draft: the same draft asked twice is one proposal, a new draft is a new one.
        return f"{KIND_PUBLISH}:{self.component}@{self.version}:notes{self.notes_id}"

    @property
    def jira_version_name(self) -> str:
        return f"{self.component} {self.version}"


def notes_hash(lines: Sequence[str]) -> str:
    """What the approver approved: a sha256 over the customer lines in order, each length-prefixed
    so moving a word from one line to the next changes it. Filing and writing compute it the same
    way, from the stored rows, so a draft that differs at write time is refused (SPEC-023-R2)."""
    digest = hashlib.sha256()
    for line in lines:
        data = line.encode("utf-8")
        digest.update(len(data).to_bytes(4, "big") + data)
    return digest.hexdigest()


def notes_description(lines: Sequence[str], template_used: bool = False) -> str:
    """The text written to the Jira version: one fixed header and one plain bullet per line.

    A line was written from Jira and pull-request text, so it is untrusted (rule 4): control and
    format characters are removed, a line break becomes a space, and a line is cut at 400. The whole
    is held to MAX_DESCRIPTION_BYTES, dropping whole lines and saying how many. When any line fell
    back to a template instead of the model's wording, one fixed line says so (SPEC-023-R2)."""
    bullets = []
    for raw in lines:
        plain = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c
                        for c in raw)
        plain = " ".join(plain.split())[:MAX_NOTE_LINE]
        if plain:
            bullets.append(f"- {plain}")
    if not bullets:
        raise ValueError("there are no customer notes to publish")
    header = "Customer release notes (drafted by Thalam, approved by a person)"
    kept = list(bullets)
    while True:
        left_out = len(bullets) - len(kept)
        tail = [f"({left_out} more lines not shown)"] if left_out else []
        if template_used:
            tail.append("(some lines use template wording, not a model's)")
        text = "\n".join([header, *kept, *tail])
        if len(text.encode("utf-8")) <= MAX_DESCRIPTION_BYTES or not kept:
            return text
        kept.pop()


DEFAULT_MAX_AGE_MINUTES = 60
MAX_MAX_AGE_MINUTES = 1440


def readiness_max_age_minutes(read: Callable[[str], str] = setting) -> int:
    """How old a readiness run may be and still back a go, from READINESS_MAX_AGE_MINUTES
    (default 60, 5 to 1440). A value outside the range is refused, never silently widened."""
    try:
        raw = read("READINESS_MAX_AGE_MINUTES")
    except MissingSetting:
        return DEFAULT_MAX_AGE_MINUTES
    if not raw.strip():
        return DEFAULT_MAX_AGE_MINUTES
    try:
        minutes = int(raw)
    except ValueError:
        raise ValueError("READINESS_MAX_AGE_MINUTES must be a whole number of minutes") from None
    if not 5 <= minutes <= MAX_MAX_AGE_MINUTES:
        raise ValueError(f"READINESS_MAX_AGE_MINUTES must be from 5 to {MAX_MAX_AGE_MINUTES}")
    return minutes


DEFAULT_EXPIRY_MINUTES = 240  # Kaval ADR-0048: a proposal not decided in 4 hours is stale
MAX_EXPIRY_MINUTES = 1440


def expiry_minutes(read: Callable[[str], str] = setting) -> int:
    """How long a filed proposal stays open, from PROPOSAL_EXPIRY_MINUTES (default 4 hours).

    Every use compares against the database's clock (`now()`), never a Python clock, so the agent,
    the approver and the executor cannot disagree about whether a proposal is still open."""
    try:
        raw = read("PROPOSAL_EXPIRY_MINUTES")
    except MissingSetting:
        return DEFAULT_EXPIRY_MINUTES
    try:
        minutes = int(raw)
    except ValueError:
        raise ValueError("PROPOSAL_EXPIRY_MINUTES must be a whole number of minutes") from None
    if not 1 <= minutes <= MAX_EXPIRY_MINUTES:
        raise ValueError(f"PROPOSAL_EXPIRY_MINUTES must be from 1 to {MAX_EXPIRY_MINUTES}")
    return minutes


MAX_REASON = 200  # also the database's CHECK on decision.reason


def clean_reason(text: str) -> str:
    """A person's reason, made safe to store and print: one line, no control characters, at most
    200 characters. It is kept for the record only; nothing ever acts on it."""
    plain = "".join(ch if ch.isprintable() else " " for ch in text)
    return " ".join(plain.split())[:MAX_REASON]
