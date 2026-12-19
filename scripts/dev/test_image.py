"""The one image for the gateway and the jobs (SPEC-012-R2): pinned, non-root, Arm, no secret in it.

The build itself runs in CI on an Arm runner (.github/workflows/images.yml); this checks the files
that decide what goes in.
"""
# covers: SPEC-012-R2

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
IGNORE = [line for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
          if line and not line.startswith("#")]
WORKFLOW_TEXT = (ROOT / ".github/workflows/images.yml").read_text(encoding="utf-8")
WORKFLOW = yaml.safe_load(WORKFLOW_TEXT)


def test_every_base_image_is_pinned_by_digest() -> None:
    bases = re.findall(r"^FROM\s+(\S+)", DOCKERFILE, re.M)
    assert bases
    for base in bases:
        assert re.search(r"@sha256:[0-9a-f]{64}$", base), base


def test_the_shipped_stage_takes_debians_security_fixes() -> None:
    # covers: SPEC-014-R1: the base image lags Debian, so a pin alone leaves fixable findings
    shipped = DOCKERFILE[DOCKERFILE.rindex("\nFROM "):]
    upgrade = shipped.index("apt-get upgrade -y")
    assert shipped.index("apt-get update") < upgrade < shipped.index("uv sync")
    # The system Python's build tools are never used (the app has its own environment).
    assert "/usr/local/bin/python -m pip uninstall -y setuptools wheel" in shipped


def test_the_image_does_not_run_as_root() -> None:
    users = re.findall(r"^USER\s+(\S+)", DOCKERFILE, re.M)
    assert users and users[-1] not in {"root", "0"}


def test_the_build_context_is_an_allow_list() -> None:
    # Everything is left out unless named, so a new secret file cannot slip in (CLAUDE.md rule 6).
    assert IGNORE[0] == "*"
    allowed = [line[1:] for line in IGNORE if line.startswith("!")]
    for path in allowed:
        assert not path.startswith((".env", ".git", ".claude", ".models", ".tools", "docs"))
        assert path != "infra" and "tfstate" not in path, path


def test_no_copy_takes_the_whole_folder() -> None:
    assert not re.search(r"^COPY\s+(--\S+\s+)*\.\s", DOCKERFILE, re.M)


def test_the_screen_models_and_opa_are_in_the_image_and_offline() -> None:
    for step in ("fetch_screen_models.py", "opa_install.py", "HF_HUB_OFFLINE=1",
                 "TRANSFORMERS_OFFLINE=1", "--extra screen", "--frozen"):
        assert step in DOCKERFILE, step


def test_the_fake_service_is_in_the_image() -> None:
    # covers: SPEC-013-R9
    assert re.search(r"^COPY scripts/dev/fake_service\.py ", DOCKERFILE, re.M)
    assert "!scripts/dev/fake_service.py" in IGNORE


def test_it_is_built_on_an_arm_runner_and_checked_before_it_is_pushed() -> None:
    job = WORKFLOW["jobs"]["image"]
    assert job["runs-on"] == "ubuntu-24.04-arm"
    assert job["permissions"] == {"contents": "read", "packages": "write",
                                  "id-token": "write", "attestations": "write"}
    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert WORKFLOW_TEXT.index("screen_check.py") < WORKFLOW_TEXT.index("docker push")
    assert "github.event_name != 'pull_request'" in WORKFLOW_TEXT  # a pull request never pushes


STEPS = WORKFLOW["jobs"]["image"]["steps"]
MAIN_ONLY = "github.event_name != 'pull_request' && github.ref == 'refs/heads/main'"


def _step(part: str) -> int:
    """The one step whose script or action holds `part`."""
    found = [i for i, s in enumerate(STEPS) if part in s.get("run", "") + s.get("uses", "")]
    assert len(found) == 1, f"{part}: {len(found)} steps"
    return found[0]


def test_a_fixable_high_or_critical_finding_stops_the_build_before_the_push() -> None:
    # covers: SPEC-014-R1
    scan = _step("--exit-code 1")
    for flag in ("--severity HIGH,CRITICAL", "--ignore-unfixed", "--scanners vuln",
                 "--ignorefile .github/trivy-ignore.yaml"):
        assert flag in STEPS[scan]["run"], flag
    assert scan < _step("docker push")
    assert "if" not in STEPS[scan] and "continue-on-error" not in STEPS[scan]


def test_each_published_digest_gets_an_sbom_a_signature_and_provenance() -> None:
    # covers: SPEC-014-R3, SPEC-014-R4
    push = _step("docker push")
    assert _step("--format cyclonedx") < push < _step("cosign sign --yes")
    attested = [s for s in STEPS if s.get("uses", "").startswith("actions/attest")]
    assert [s["uses"].split("@")[0] for s in attested] == [
        "actions/attest-build-provenance", "actions/attest"]
    for step in attested:
        assert step["with"]["subject-digest"] == "${{ steps.push.outputs.digest }}"
    assert attested[1]["with"]["sbom-path"]
    assert "secrets." not in WORKFLOW_TEXT  # keyless: nothing to keep or to leak


def test_the_downloaded_tools_are_checked_before_they_run() -> None:
    # covers: SPEC-014-R4
    for tool in ("trivy", "cosign"):
        script = STEPS[_step(f"releases/download/v${{{tool.upper()}_VERSION}}")]["run"]
        assert "sha256sum --check --strict" in script
        assert re.fullmatch(r"[0-9a-f]{64}", WORKFLOW["env"][f"{tool.upper()}_SHA256"])


def test_a_pull_request_neither_publishes_nor_signs() -> None:
    # covers: SPEC-014-R5
    publishing = [s for s in STEPS[_step("docker push"):]]
    assert len(publishing) >= 4
    for step in publishing:
        assert step["if"] == MAIN_ONLY, step


def test_every_accepted_finding_has_a_reason_and_an_end_date() -> None:
    # covers: SPEC-014-R2
    entries = yaml.safe_load(
        (ROOT / ".github/trivy-ignore.yaml").read_text(encoding="utf-8"))["vulnerabilities"]
    for entry in entries:
        assert entry["id"] and entry["statement"].strip(), entry
        assert isinstance(entry["expired_at"], date), entry
        assert entry.get("paths") or entry.get("purls"), entry  # never the whole image


def test_every_action_is_pinned_by_commit() -> None:
    for used in re.findall(r"uses:\s*(\S+)", WORKFLOW_TEXT):
        assert re.search(r"@[0-9a-f]{40}$", used), used
