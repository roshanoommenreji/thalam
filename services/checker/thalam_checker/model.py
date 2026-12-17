"""What a check is given and what it answers (SPEC-009-R3, R4).

`Facts` holds every input the twelve checks need. A field left as `None` means "could not be
answered" (a source was down, no evidence exists): the check says `unknown`, which counts as a
failure of that check's severity, never as a pass. Nothing here is free text. Every reason is one of
a fixed set of words and every evidence pointer is a short key such as a Jira key or a run id, held
to the same pattern the database checks, so an issue summary, a commit message or a scanner's
finding title cannot become part of a report (CLAUDE.md rule 4).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ALL_NAMES = ("ci_green", "scope_done", "scan_no_critical", "image_signed", "sbom_present",
             "upstream_ready", "change_approved", "in_window", "not_frozen", "rollback_plan",
             "order_ok", "window_overlap")

# Question 5 of SPEC-009, written once. The verdict reads this and nothing else.
SEVERITY = {
    "ci_green": "blocking", "scope_done": "blocking", "scan_no_critical": "blocking",
    "upstream_ready": "blocking", "change_approved": "blocking", "in_window": "blocking",
    "not_frozen": "blocking", "order_ok": "blocking",
    "image_signed": "advisory", "sbom_present": "advisory", "rollback_plan": "advisory",
    "window_overlap": "advisory",
}

REASONS = frozenset({
    "ok", "no_evidence", "source_unreadable",
    "ci_not_green", "items_open", "critical_findings", "image_unsigned", "sbom_missing",
    "upstream_not_released", "change_not_approved", "no_change", "outside_window", "in_freeze",
    "no_rollback_plan", "ships_after_dependency", "windows_overlap",
})

POINTER = re.compile(r"[A-Za-z0-9._@:#-]{0,60}")  # the same pattern as the database check
REASON = re.compile(r"[a-z_]{1,40}")


def pointer(text: str | None) -> str:
    """Make a short key safe to store: spaces become @, and anything else outside the pattern
    makes the whole pointer empty, so odd text is dropped rather than cleaned and kept."""
    if not text:
        return ""
    joined = re.sub(r"\s+", "@", text.strip())
    return joined if POINTER.fullmatch(joined) else ""


@dataclass(frozen=True)
class Result:
    name: str
    severity: str
    result: str  # pass | fail | unknown
    reason: str
    evidence: str

    def __post_init__(self) -> None:
        if self.name not in ALL_NAMES:
            raise ValueError("not one of the twelve checks")
        if self.severity not in ("blocking", "advisory"):
            raise ValueError("severity is blocking or advisory")
        if self.result not in ("pass", "fail", "unknown"):
            raise ValueError("a result is pass, fail or unknown")
        if not REASON.fullmatch(self.reason) or self.reason not in REASONS:
            raise ValueError("a reason is one of the fixed words")
        if not POINTER.fullmatch(self.evidence):
            raise ValueError("evidence is a short key, never prose")


@dataclass(frozen=True)
class Facts:
    """Everything the twelve checks read. `None` means unknown."""

    ci: str | None = None  # "passed" | "failed"
    ci_ref: str = ""
    open_items: int | None = None
    first_open_key: str = ""
    critical_findings: int | None = None
    scan_ref: str = ""
    image_signed: bool | None = None
    image_ref: str = ""
    sbom: bool | None = None
    sbom_ref: str = ""
    upstream_unreleased: tuple[str, ...] | None = None  # "component version" labels
    change_state: str | None = None  # "approved" | "not_approved" | "none"
    change_number: str = ""
    change_in_window: bool | None = None
    frozen: bool | None = None
    rollback: bool | None = None
    rollback_ref: str = ""
    must_go_first: tuple[str, ...] | None = None
    overlaps: tuple[str, ...] | None = None
