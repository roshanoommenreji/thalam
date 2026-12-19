"""Everything the clusters would apply is built and checked against its schema (SPEC-015-R11).

The script renders what Flux would apply; kubeconform judges it in CI (.github/workflows/ci.yml,
job `manifests`). This checks that nothing is left out of the render and that the job cannot pass
by skipping.
"""
# covers: SPEC-015-R11

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
import render_manifests
import yaml

ROOT = Path(__file__).resolve().parents[2]
CI_TEXT = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
JOB: dict[str, Any] = yaml.safe_load(CI_TEXT)["jobs"]["manifests"]
SCRIPT = "\n".join(step.get("run", "") for step in JOB["steps"])
needs_tools = pytest.mark.skipif(
    not (shutil.which("kubectl") and shutil.which("helm")), reason="kubectl or helm is missing"
)


def _objects(folder: Path) -> list[tuple[str, str]]:
    found = []
    for path in folder.glob("*.yaml"):
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            if doc:
                found.append((doc["kind"], doc["metadata"]["name"]))
    return found


@needs_tools
def test_every_object_under_platform_apps_and_clusters_is_rendered(tmp_path: Path) -> None:
    render_manifests.render(ROOT, tmp_path)
    rendered = set(_objects(tmp_path))
    for area in ("platform", "apps", "clusters"):
        for path in (ROOT / "deploy" / area).rglob("*.yaml"):
            if path.name == "kustomization.yaml" and "kustomize.config" in path.read_text("utf-8"):
                continue
            for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
                if doc:
                    assert (doc["kind"], doc["metadata"]["name"]) in rendered, path
    # The chart too: it is what the HelmRelease puts on the cluster.
    assert ("Deployment", "gateway") in rendered


@needs_tools
def test_a_broken_folder_stops_the_render(tmp_path: Path) -> None:
    folder = tmp_path / "repo" / "deploy" / "platform" / "broken"
    folder.mkdir(parents=True)
    (folder / "kustomization.yaml").write_text("resources:\n  - absent.yaml\n", "utf-8")
    with pytest.raises(SystemExit):
        render_manifests.render(tmp_path / "repo", tmp_path / "out")


def test_the_job_is_strict_and_misses_no_schema() -> None:
    assert "render_manifests.py" in SCRIPT
    assert "-strict" in SCRIPT
    assert "-ignore-missing-schemas" not in SCRIPT
    assert "-skip" not in SCRIPT


def test_the_job_proves_a_misspelt_field_is_refused() -> None:
    assert "validationAction:" in SCRIPT  # the Kyverno schema
    assert "dependOn:" in SCRIPT  # the Flux schema


def test_the_tool_and_the_schemas_are_pinned_and_checked() -> None:
    env = JOB["env"]
    assert len(env["KUBECONFORM_SHA256"]) == len(env["FLUX_SCHEMAS_SHA256"]) == 64
    assert len(env["K8S_SCHEMAS_COMMIT"]) == len(env["CRD_CATALOG_COMMIT"]) == 40
    assert SCRIPT.count("sha256sum --check --strict") == 2
    assert "/master/" not in SCRIPT and "/main/" not in SCRIPT
    # The versions judged are the versions the VM runs.
    boot = (ROOT / "infra" / "modules" / "staging-vm" / "main.tf").read_text(encoding="utf-8")
    assert f"/download/v{env['K8S_VERSION']}%2Bk3s1/" in boot
    assert f"/download/v{env['FLUX_VERSION']}/" in boot
    for step in JOB["steps"]:
        if "uses" in step:
            assert len(step["uses"].split("@")[1].split()[0]) == 40
