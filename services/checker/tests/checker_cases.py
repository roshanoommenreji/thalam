"""Shared cases for the checker's tests: one good release and the change that breaks each check."""

from __future__ import annotations

from typing import Any

from thalam_checker.model import Facts

GOOD = Facts(
    ci="passed", ci_ref="run-41", open_items=0, critical_findings=0, scan_ref="scan-9",
    image_signed=True, image_ref="img-3", sbom=True, sbom_ref="sbom-3",
    upstream_unreleased=(), change_state="approved", change_number="CHG0030001",
    change_in_window=True, frozen=False, rollback=True, rollback_ref="plan-2",
    must_go_first=(), overlaps=())

# (the check, what to change in GOOD, the fixed reason when it fails)
FAILS: list[tuple[str, dict[str, Any], str]] = [
    ("ci_green", {"ci": "failed"}, "ci_not_green"),
    ("scope_done", {"open_items": 2, "first_open_key": "PAY-12"}, "items_open"),
    ("scan_no_critical", {"critical_findings": 1}, "critical_findings"),
    ("image_signed", {"image_signed": False}, "image_unsigned"),
    ("sbom_present", {"sbom": False}, "sbom_missing"),
    ("upstream_ready", {"upstream_unreleased": ("ledger-svc 2.0.0",)}, "upstream_not_released"),
    ("change_approved", {"change_state": "not_approved"}, "change_not_approved"),
    ("change_approved", {"change_state": "none"}, "no_change"),
    ("in_window", {"change_in_window": False}, "outside_window"),
    ("not_frozen", {"frozen": True}, "in_freeze"),
    ("rollback_plan", {"rollback": False}, "no_rollback_plan"),
    ("order_ok", {"must_go_first": ("ledger-svc 2.1.0",)}, "ships_after_dependency"),
    ("window_overlap", {"overlaps": ("ledger-svc",)}, "windows_overlap"),
]
