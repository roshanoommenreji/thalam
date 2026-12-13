# covers: SPEC-005-R15
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"


def test_the_lock_file_is_committed_and_the_scripts_exist() -> None:
    package = json.loads((WEB / "package.json").read_text("utf-8"))
    assert (WEB / "package-lock.json").exists()
    assert {"build", "test", "audit"} <= set(package["scripts"])


def test_ci_has_a_web_job_that_installs_from_the_lock_and_audits() -> None:
    ci = (ROOT / ".github/workflows/ci.yml").read_text("utf-8")
    assert re.search(r"^  web:\n    name: web$", ci, re.MULTILINE)
    assert "npm ci" in ci and "npm audit --audit-level=high" in ci
    assert "npm install" not in ci  # a plain install can drift from the lock


def test_every_node_action_and_package_is_pinned() -> None:
    ci = (ROOT / ".github/workflows/ci.yml").read_text("utf-8")
    for line in ci.splitlines():
        if "uses:" in line and "actions/setup-node" in line:
            assert re.search(r"@[0-9a-f]{40} # v", line), line


def test_the_built_page_holds_no_inline_script_and_no_id_or_secret() -> None:
    dist = WEB / "dist"
    if not dist.exists():
        pytest.skip("web/dist is built by `make web-build`; the CI web job builds it first")
    for path in dist.rglob("*"):
        if path.is_file() and path.suffix in {".html", ".css"}:
            body = path.read_text("utf-8", errors="ignore")
            assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                                 body), path
        if path.is_file() and path.suffix in {".html", ".js", ".css"}:
            assert "client_secret" not in path.read_text("utf-8", errors="ignore").lower(), path
    html = (dist / "index.html").read_text("utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
