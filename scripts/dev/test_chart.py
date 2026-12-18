"""The chart that runs Thalam on the staging VM (SPEC-012-R9, R10), checked on `helm template`."""
# covers: SPEC-012-R9, SPEC-012-R10

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "deploy" / "chart"
HELM = shutil.which("helm")
DIGEST = "sha256:" + "0" * 64
pytestmark = pytest.mark.skipif(HELM is None, reason="helm is not installed")


def _render(*sets: str) -> list[dict[str, Any]]:
    assert HELM
    args = [HELM, "template", "thalam", str(CHART)]
    for value in sets:
        args += ["--set", value]
    done = subprocess.run(args, capture_output=True, text=True, check=True)
    return [d for d in yaml.safe_load_all(done.stdout) if d]


@pytest.fixture(scope="module")
def docs() -> list[dict[str, Any]]:
    return _render(f"image.digest={DIGEST}")


def _pods(docs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {d["metadata"]["name"]: d["spec"]["template"]["spec"]
            for d in docs if d["kind"] in {"Deployment", "Job"}}


def _containers(pod: dict[str, Any]) -> list[dict[str, Any]]:
    return [*pod.get("initContainers", []), *pod["containers"]]


def _env(pod: dict[str, Any]) -> dict[str, str]:
    return {e["name"]: e.get("value", "") for c in _containers(pod) for e in c.get("env", [])}


def _secrets(pod: dict[str, Any]) -> set[str]:
    return {f["secretRef"]["name"] for c in _containers(pod) for f in c.get("envFrom", [])}


def test_the_chart_has_the_five_workloads(docs: list[dict[str, Any]]) -> None:
    assert sorted(_pods(docs)) == ["gateway", "ollama", "postgres", "pull-model", "seed"]


def test_it_refuses_to_render_without_the_image_digest() -> None:
    with pytest.raises(subprocess.CalledProcessError):
        _render()


def test_every_image_is_pinned_by_digest(docs: list[dict[str, Any]]) -> None:
    for name, pod in _pods(docs).items():
        for container in _containers(pod):
            assert "@sha256:" in container["image"], name


def test_no_pod_uses_the_host_network_or_a_cluster_token(docs: list[dict[str, Any]]) -> None:
    for name, pod in _pods(docs).items():
        assert not pod.get("hostNetwork"), name
        assert pod["automountServiceAccountToken"] is False, name


def test_each_pod_reads_only_its_own_secret(docs: list[dict[str, Any]]) -> None:
    assert {name: _secrets(pod) for name, pod in _pods(docs).items()} == {
        "gateway": {"thalam-gateway"}, "postgres": {"thalam-postgres"},
        "seed": {"thalam-seed"}, "ollama": set(), "pull-model": set()}
    for name, pod in _pods(docs).items():
        assert not any("valueFrom" in e for c in _containers(pod) for e in c.get("env", [])), name


def test_no_pod_can_reach_the_vms_identity_endpoint(docs: list[dict[str, Any]]) -> None:
    # The endpoint would hand any pod the VM's identity, and with it the whole Key Vault.
    (policy,) = [d for d in docs if d["kind"] == "NetworkPolicy"]
    assert policy["spec"]["podSelector"] == {} and policy["spec"]["policyTypes"] == ["Egress"]
    blocks = [to["ipBlock"] for rule in policy["spec"]["egress"] for to in rule["to"]
              if "ipBlock" in to]
    assert blocks == [{"cidr": "0.0.0.0/0",
                       "except": ["169.254.169.254/32", "168.63.129.16/32"]}]


def test_nothing_can_call_a_hosted_model(docs: list[dict[str, Any]]) -> None:
    for name, pod in _pods(docs).items():
        env = _env(pod)
        assert env.get("LLM_HOSTED_ROUTES", "") == "", name
        assert not any(k.startswith(("ANTHROPIC", "SEARCH_", "SLACK_")) or "_WRITE_" in k
                       or "SEED" in k for k in env), name


def test_the_web_chat_is_probed_from_inside_the_pod(docs: list[dict[str, Any]]) -> None:
    # It listens on 127.0.0.1 only, so an HTTP probe from the node would never reach it.
    probe = _pods(docs)["gateway"]["containers"][0]["readinessProbe"]
    assert "exec" in probe and "127.0.0.1" in " ".join(probe["exec"]["command"])


def test_nothing_is_exposed_outside_the_cluster(docs: list[dict[str, Any]]) -> None:
    assert not [d for d in docs if d["kind"] == "Ingress"]
    for service in (d for d in docs if d["kind"] == "Service"):
        assert service["spec"].get("type", "ClusterIP") == "ClusterIP"
        assert service["metadata"]["name"] != "gateway"
