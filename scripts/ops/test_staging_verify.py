"""`make staging-verify`: a pass record only when everything running is what git says."""
# covers: SPEC-015-R6, SPEC-019-R5

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import staging_verify

COMMIT = "a" * 40
DIGEST = "sha256:" + "b" * 64
IMAGE = f"ghcr.io/roshanoommenreji/thalam@{DIGEST}"
READY = {"type": "Ready", "status": "True"}


def _flux() -> list[dict[str, Any]]:
    revision = f"main@sha1:{COMMIT}"
    items: list[dict[str, Any]] = [
        {"kind": "GitRepository", "metadata": {"name": "thalam"},
         "status": {"conditions": [READY], "artifact": {"revision": revision}}},
        {"kind": "HelmRelease", "metadata": {"name": "thalam"},
         "status": {"conditions": [READY],
                    "history": [{"chartVersion": f"0.1.0+{COMMIT[:12]}"}]}},
    ]
    for name in ("thalam", "kyverno", "policy", "app"):
        items.append({"kind": "Kustomization", "metadata": {"name": name},
                      "status": {"conditions": [READY], "lastAppliedRevision": revision}})
    return items


def _deploy(name: str, image: str = IMAGE, available: int = 1) -> dict[str, Any]:
    return {"kind": "Deployment", "metadata": {"name": name},
            "spec": {"replicas": 1, "template": {"spec": {"containers": [{"image": image}]}}},
            "status": {"availableReplicas": available}}


def _job(name: str, succeeded: int = 1) -> dict[str, Any]:
    return {"kind": "Job", "metadata": {"name": name},
            "spec": {"template": {"spec": {"containers": [{"image": IMAGE}]}}},
            "status": {"succeeded": succeeded}}


class Cluster:
    """What the VM and git answer. Change one field to break one thing."""

    def __init__(self) -> None:
        self.flux = _flux()
        self.work = [_deploy("gateway"), _deploy("approver"), _deploy("executor"),
                     _deploy("ollama", "ollama/ollama@sha256:x"), _job("seed-bbbbbbbb")]
        self.policy, self.health, self.signed = 0, 0, 0
        self.beat = "1"  # what the heartbeat query prints: one fresh row
        self.on_main, self.released = 0, DIGEST

    def ssh(self, args: list[str], stdin: str | None, capture: bool) -> tuple[int, str]:
        command = args[-1]
        if "gitrepositories" in command:
            return 0, json.dumps({"items": self.flux})
        if "deploy,job" in command:
            return 0, json.dumps({"items": self.work})
        if "imagevalidatingpolicy" in command:
            return self.policy, ""
        if "alert_state" in command:
            return 0, self.beat + "\n"
        assert "healthz" in command
        return self.health, ""

    def run(self, args: list[str], env: dict[str, str], capture: bool) -> tuple[int, str]:
        if args[0] == "terraform":
            return 0, "192.0.2.10"
        if args[:2] == ["git", "merge-base"]:
            return self.on_main, ""
        if args[:2] == ["git", "show"]:
            assert args[2] == f"{COMMIT}:deploy/apps/staging/release.yaml"
            return 0, f"spec:\n  values:\n    image:\n      digest: {self.released}\n"
        if args[0] == "gh":
            return self.signed, ""
        return 0, ""


def _verify(cluster: Cluster, folder: Path) -> int:
    return staging_verify.main(run=cluster.run, ssh=cluster.ssh, env={}, folder=folder)


def test_a_pass_writes_a_record_with_no_name_or_address(tmp_path: Path) -> None:
    assert _verify(Cluster(), tmp_path) == 0
    (file,) = tmp_path.iterdir()
    assert file.name == "b" * 64 + ".json"
    record = json.loads(file.read_text(encoding="utf-8"))
    assert set(record) == {"digest", "commit", "time", "checks"}
    assert record["digest"] == DIGEST and record["commit"] == COMMIT
    assert tuple(record["checks"]) == staging_verify.CHECKS and all(record["checks"].values())
    assert "192.0.2.10" not in file.read_text(encoding="utf-8")


def _break(cluster: Cluster, what: str) -> None:
    if what == "flux not ready":
        cluster.flux[1]["status"]["conditions"] = [{"type": "Ready", "status": "False"}]
    elif what == "a step on an older commit":
        cluster.flux[-1]["status"]["lastAppliedRevision"] = "main@sha1:" + "c" * 40
    elif what == "the chart on an older commit":
        cluster.flux[1]["status"]["history"] = [{"chartVersion": "0.1.0+cccccccccccc"}]
    elif what == "another image running":
        cluster.work[0] = _deploy("gateway", IMAGE.replace("b" * 64, "d" * 64))
    elif what == "a pod not available":
        cluster.work[1] = _deploy("approver", available=0)
    elif what == "no executor":
        del cluster.work[2]
    elif what == "seed not finished":
        cluster.work[-1] = _job("seed-bbbbbbbb", succeeded=0)
    elif what == "no policy":
        cluster.policy = 1
    elif what == "chat not answering":
        cluster.health = 1
    elif what == "alerts silent":
        cluster.beat = "0"  # SPEC-019-R5: no heartbeat in 15 minutes
    elif what == "commit not on main":
        cluster.on_main = 1
    elif what == "git names another digest":
        cluster.released = "sha256:" + "e" * 64
    else:
        cluster.signed = 1


@pytest.mark.parametrize("what", [
    "flux not ready", "a step on an older commit", "the chart on an older commit",
    "another image running", "a pod not available", "no executor", "seed not finished",
    "no policy", "chat not answering", "alerts silent", "commit not on main",
    "git names another digest",
    "signature does not verify",
])
def test_one_failed_check_writes_nothing(tmp_path: Path, what: str) -> None:
    cluster = Cluster()
    _break(cluster, what)
    assert _verify(cluster, tmp_path) == 1
    assert list(tmp_path.iterdir()) == []
