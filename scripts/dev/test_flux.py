"""What Flux installs on staging, and in what order (SPEC-015-R1, R2, R5)."""
# covers: SPEC-015-R1, SPEC-015-R2, SPEC-015-R5

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"


def _docs(path: Path) -> list[dict[str, Any]]:
    return [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if d]


def _folder(path: Path) -> list[dict[str, Any]]:
    """What a folder's kustomization.yaml applies: the listed files and nothing else."""
    (listing,) = _docs(path / "kustomization.yaml")
    return [doc for name in listing["resources"] for doc in _docs(path / name)]


STEPS = {d["metadata"]["name"]: d["spec"] for d in _folder(DEPLOY / "clusters" / "staging")}


def test_kyverno_then_the_rule_then_the_app() -> None:
    assert [d["name"] for d in STEPS["policy"]["dependsOn"]] == ["kyverno"]
    assert [d["name"] for d in STEPS["app"]["dependsOn"]] == ["policy"]
    for name, spec in STEPS.items():
        assert spec["wait"] is True, name
        assert spec["sourceRef"] == {"kind": "GitRepository", "name": "thalam"}, name


def test_each_step_points_at_a_folder_that_exists() -> None:
    for spec in STEPS.values():
        assert _folder(ROOT / spec["path"].removeprefix("./"))


def test_the_app_is_the_chart_from_git_at_a_digest() -> None:
    (release,) = _folder(DEPLOY / "apps" / "staging")
    spec = release["spec"]
    assert spec["chart"]["spec"]["chart"] == "./deploy/chart"
    assert spec["chart"]["spec"]["reconcileStrategy"] == "Revision"
    assert spec["releaseName"] == "thalam" and spec["targetNamespace"] == "default"
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", spec["values"]["image"]["digest"])
    assert spec["values"]["environment"] == "staging"


def test_a_slow_first_install_is_waited_for_and_retried() -> None:
    # covers: SPEC-015-R12
    """Prod's first install failed at Helm's 5-minute default and Flux never retried."""
    staging = _docs(DEPLOY / "apps" / "staging" / "release.yaml")[0]["spec"]
    prod = _docs(DEPLOY / "apps" / "prod" / "release.yaml")[0]["spec"]
    for spec in (staging, prod):
        assert spec["timeout"] == "15m"
        for action in ("install", "upgrade"):
            assert spec[action]["strategy"]["name"] == "RetryOnFailure"
            assert spec[action]["strategy"]["retryInterval"] == "2m"
    keys = ("timeout", "install", "upgrade")
    assert {k: staging[k] for k in keys} == {k: prod[k] for k in keys}


def test_kyverno_is_pinned_and_keeps_the_reports_an_audit_needs() -> None:
    (release,) = [d for d in _folder(DEPLOY / "platform" / "kyverno") if d["kind"] == "HelmRelease"]
    assert release["spec"]["chart"]["spec"]["version"] == "3.10.0"
    values = release["spec"]["values"]
    assert values["backgroundController"]["enabled"] is False
    assert values["cleanupController"]["enabled"] is False
    assert values.get("reportsController", {}).get("enabled", True) is True


def test_kyvernos_pods_cannot_reach_the_vms_identity() -> None:
    # covers: SPEC-012-R9: a new namespace would otherwise be able to read the vault as the VM
    docs = _folder(DEPLOY / "platform" / "kyverno")
    (policy,) = [d for d in docs if d["kind"] == "NetworkPolicy"]
    assert policy["metadata"]["namespace"] == "kyverno" and policy["spec"]["podSelector"] == {}
    blocked = policy["spec"]["egress"][0]["to"][1]["ipBlock"]["except"]
    assert blocked == ["169.254.169.254/32", "168.63.129.16/32"]


def test_no_git_credential_is_asked_for() -> None:
    for path in DEPLOY.rglob("*.yaml"):
        if "chart" not in path.parts:
            assert "secretRef:" not in path.read_text(encoding="utf-8"), path.name
