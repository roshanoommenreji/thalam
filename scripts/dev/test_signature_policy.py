"""The cluster's rule for the app image, and the CI job that tries it (SPEC-015-R3, R4).

The rule itself is judged in CI by Kyverno's own tool against two published images, one signed and
one not (.github/workflows/signature-policy.yml). This checks that the rule and the job say what
they must.
"""
# covers: SPEC-015-R3, SPEC-015-R4

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
PLATFORM = ROOT / "deploy" / "platform"
IMAGE = "ghcr.io/roshanoommenreji/thalam"
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "signature-policy.yml"
WORKFLOW_TEXT = WORKFLOW_PATH.read_text(encoding="utf-8")


def _load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


SPEC = _load(PLATFORM / "policy" / "policy.yaml")["spec"]


def test_only_images_yml_on_main_is_trusted() -> None:
    (attestor,) = SPEC["attestors"]
    (identity,) = attestor["cosign"]["keyless"]["identities"]
    assert identity == {
        "issuer": "https://token.actions.githubusercontent.com",
        "subject": "https://github.com/roshanoommenreji/thalam/.github/workflows/images.yml"
                   "@refs/heads/main",
    }


def test_it_covers_our_image_by_tag_and_by_digest() -> None:
    globs = [ref["glob"] for ref in SPEC["matchImageReferences"]]
    assert globs == [f"{IMAGE}:*", f"{IMAGE}@*"]
    # Third-party containers in the same pod are not asked for our signature.
    ours = next(v["expression"] for v in SPEC["variables"] if v["name"] == "ours")
    assert f"'{IMAGE}:'" in ours and f"'{IMAGE}@'" in ours


def test_a_check_that_cannot_be_made_is_a_refusal_and_the_first_rollout_only_watches() -> None:
    assert SPEC["failurePolicy"] == "Fail"
    assert SPEC["validationConfigurations"]["required"] is True
    # Becomes [Deny] by a pull request after the first staging boot (SPEC-015, Rollout).
    assert SPEC["validationActions"] == ["Audit"]


def test_the_job_tries_one_signed_and_one_unsigned_image() -> None:
    signed = _load(PLATFORM / "checks" / "signed.yaml")["spec"]["containers"]
    unsigned = _load(PLATFORM / "checks" / "unsigned.yaml")["spec"]["containers"]
    for containers in (signed, unsigned):
        (only,) = containers
        assert only["image"].startswith(f"{IMAGE}@sha256:")
    assert signed[0]["image"] != unsigned[0]["image"]
    # Both outcomes are asserted: a rule that matches nothing must not look like a pass.
    assert "pass: 1, fail: 0, warn: 0, error: 0" in WORKFLOW_TEXT
    assert "pass: 0, fail: 1, warn: 0, error: 0" in WORKFLOW_TEXT


def test_the_tool_is_pinned_and_checked_and_the_job_holds_no_write_access() -> None:
    workflow = _load(WORKFLOW_PATH)
    assert workflow["permissions"] == {"contents": "read"}
    assert "sha256sum --check --strict" in WORKFLOW_TEXT
    assert len(workflow["env"]["KYVERNO_SHA256"]) == 64
    for job in workflow["jobs"].values():
        assert "permissions" not in job
        for step in job["steps"]:
            if "uses" in step:
                assert len(step["uses"].split("@")[1].split()[0]) == 40
