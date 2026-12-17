"""What each readiness reason and answer is called in plain words (SPEC-009-R8, R10, R11).

The checker's report, the chat's answer and the Slack card all say the same thing, from this one
table. No word here comes from a person, Jira, ServiceNow or a scanner: a reason is one of a fixed
set the database also checks, and an answer is one of three.
"""

from __future__ import annotations

SENTENCE = {
    "ok": "ok",
    "no_evidence": "no evidence on file",
    "source_unreadable": "the source could not be read",
    "ci_not_green": "CI is not green",
    "items_open": "Jira issues are still open",
    "critical_findings": "the scan found critical findings",
    "image_unsigned": "the image is not signed",
    "sbom_missing": "no SBOM on file",
    "upstream_not_released": "a release it needs has not shipped",
    "change_not_approved": "the change has not been approved",
    "no_change": "no change request exists",
    "outside_window": "the planned day is outside the change window",
    "in_freeze": "the release window touches a freeze",
    "no_rollback_plan": "no rollback plan on file",
    "ships_after_dependency": "a release it needs is planned after it",
    "windows_overlap": "a release it needs is in flight on the same days",
}
WORD = {"pass": "pass", "fail": "FAIL", "unknown": "UNKNOWN"}
