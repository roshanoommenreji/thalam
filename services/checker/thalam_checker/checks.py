"""The twelve readiness checks, each a pure function of `Facts` (SPEC-009-R3).

A check reads only its own facts, answers `pass`, `fail` or `unknown`, and gives a fixed reason and
a pointer to its evidence. Nothing here reads a database or a network, so each one is tested with a
good case and a failing case and nothing else. `evaluate` runs all twelve in the spec's order.
"""

from __future__ import annotations

from collections.abc import Callable

from thalam_checker.model import SEVERITY, Facts, Result, pointer


def _answer(name: str, result: str, reason: str, evidence: str = "") -> Result:
    return Result(name, SEVERITY[name], result, reason, pointer(evidence))


def _unknown(name: str, reason: str = "source_unreadable") -> Result:
    return _answer(name, "unknown", reason)


def _yes(name: str, evidence: str = "") -> Result:
    return _answer(name, "pass", "ok", evidence)


def ci_green(f: Facts) -> Result:
    if f.ci is None:
        return _unknown("ci_green", "no_evidence")
    if f.ci == "passed":
        return _yes("ci_green", f.ci_ref)
    return _answer("ci_green", "fail", "ci_not_green", f.ci_ref)


def scope_done(f: Facts) -> Result:
    if f.open_items is None:
        return _unknown("scope_done")
    if f.open_items == 0:
        return _yes("scope_done")
    return _answer("scope_done", "fail", "items_open", f.first_open_key)


def scan_no_critical(f: Facts) -> Result:
    if f.critical_findings is None:
        return _unknown("scan_no_critical", "no_evidence")
    if f.critical_findings == 0:
        return _yes("scan_no_critical", f.scan_ref)
    return _answer("scan_no_critical", "fail", "critical_findings", f.scan_ref)


def image_signed(f: Facts) -> Result:
    if f.image_signed is None:
        return _unknown("image_signed", "no_evidence")
    if f.image_signed:
        return _yes("image_signed", f.image_ref)
    return _answer("image_signed", "fail", "image_unsigned", f.image_ref)


def sbom_present(f: Facts) -> Result:
    if f.sbom is None:
        return _unknown("sbom_present", "no_evidence")
    if f.sbom:
        return _yes("sbom_present", f.sbom_ref)
    return _answer("sbom_present", "fail", "sbom_missing", f.sbom_ref)


def upstream_ready(f: Facts) -> Result:
    if f.upstream_unreleased is None:
        return _unknown("upstream_ready")
    if not f.upstream_unreleased:
        return _yes("upstream_ready")
    return _answer("upstream_ready", "fail", "upstream_not_released", f.upstream_unreleased[0])


def change_approved(f: Facts) -> Result:
    if f.change_state is None:
        return _unknown("change_approved")
    if f.change_state == "approved":
        return _yes("change_approved", f.change_number)
    if f.change_state == "none":
        return _answer("change_approved", "fail", "no_change")
    return _answer("change_approved", "fail", "change_not_approved", f.change_number)


def in_window(f: Facts) -> Result:
    if f.change_in_window is None:
        # With no change request there is no window to be in: say that, not "unreadable".
        reason = "no_change" if f.change_state == "none" else "source_unreadable"
        return _unknown("in_window", reason)
    if f.change_in_window:
        return _yes("in_window", f.change_number)
    return _answer("in_window", "fail", "outside_window", f.change_number)


def not_frozen(f: Facts) -> Result:
    if f.frozen is None:
        return _unknown("not_frozen")
    return _answer("not_frozen", "fail", "in_freeze") if f.frozen else _yes("not_frozen")


def rollback_plan(f: Facts) -> Result:
    if f.rollback is None:
        return _unknown("rollback_plan", "no_evidence")
    if f.rollback:
        return _yes("rollback_plan", f.rollback_ref)
    return _answer("rollback_plan", "fail", "no_rollback_plan", f.rollback_ref)


def order_ok(f: Facts) -> Result:
    if f.must_go_first is None:
        return _unknown("order_ok")
    if not f.must_go_first:
        return _yes("order_ok")
    return _answer("order_ok", "fail", "ships_after_dependency", f.must_go_first[0])


def window_overlap(f: Facts) -> Result:
    if f.overlaps is None:
        return _unknown("window_overlap")
    if not f.overlaps:
        return _yes("window_overlap")
    return _answer("window_overlap", "fail", "windows_overlap", f.overlaps[0])


ALL: tuple[Callable[[Facts], Result], ...] = (
    ci_green, scope_done, scan_no_critical, image_signed, sbom_present, upstream_ready,
    change_approved, in_window, not_frozen, rollback_plan, order_ok, window_overlap)


def evaluate(facts: Facts) -> list[Result]:
    return [check(facts) for check in ALL]
