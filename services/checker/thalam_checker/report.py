"""The readiness report, in fixed words (SPEC-009-R8, R10).

One line per check: its answer, severity, name, a fixed sentence for the reason and the evidence
pointer. Nothing a person wrote reaches it, and the last line says where the evidence came from, so
a green fixture is never mistaken for a green pipeline.
"""

from __future__ import annotations

from collections.abc import Iterable

from thalam_checker.model import Result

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


def render(label: str, verdict: str, results: Iterable[Result], source: str,
           run_id: int) -> list[str]:
    lines = [f"readiness of {label}: {verdict} (run {run_id})"]
    for r in results:
        pointer = f" [{r.evidence}]" if r.evidence else ""
        lines.append(f"{WORD[r.result]:<8}{r.severity:<9}{r.name:<18}{SENTENCE[r.reason]}{pointer}")
    note = "seeded, not from a real pipeline" if source == "seeded" else source
    lines.append(f"evidence: {note}")
    return lines
