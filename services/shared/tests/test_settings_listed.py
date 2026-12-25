# covers: SPEC-007-R14, SPEC-008-R15, SPEC-009-R14, SPEC-010-R15, SPEC-010-R16
"""K3: every setting the code reads is named in `.env.example`.

K3's change rule says a new name is added to `.env.example` in the same change as the code that
reads it. Nothing checked that, so a name could ship with no placeholder. This scans the source
(parsed, not run) for upper-case names and compares them to the file. No database is needed and no
`.env` is read: only `.env.example`, which holds placeholders.

How the scan works: any string constant shaped like an environment name (`UPPER_CASE` with at least
one underscore) in a non-test module under `services`, `scripts` or `migrations`. That catches
`setting("X")`, `env["X"]`, `env.get("X")` and the key tuples in `check_sandboxes.py`. If a future
module holds an unrelated constant of that shape, add it to `NOT_SETTINGS` with the reason.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
NAME = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")
SOURCE_ROOTS = ("services", "scripts", "migrations")

# Names the code uses that are not meant to be in `.env.example`, each with the reason.
NOT_IN_ENV_EXAMPLE = {
    "THALAM_REQUIRE_DB": "a CI switch: ci.yml sets it to 1; K3 lists it, .env.example does not",
}
NOT_SETTINGS = {
    "GITHUB_STEP_SUMMARY": "set by the GitHub runner; spec_coverage.py appends the table to it",
    "ARM_SUBSCRIPTION_ID": "tf.py sets it for Terraform from `az account show`, never from .env",
    "EMAIL_ADDRESS": "a Presidio entity name in screen/pii.py, not a setting",
    "PHONE_NUMBER": "a Presidio entity name in screen/pii.py, not a setting",
}

# K3's table, "Names the code reads today": a floor, so the scan below can never go vacuous.
K3_TABLE = {
    "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD",
    "THALAM_LOADER_PASSWORD", "THALAM_READER_PASSWORD", "THALAM_REQUIRE_DB",
    "JIRA_SANDBOX_CLOUD_ID", "JIRA_SANDBOX_EMAIL", "JIRA_READ_TOKEN", "SERVICENOW_BASE_URL",
    "SERVICENOW_READ_USER", "SERVICENOW_READ_PASSWORD", "SLACK_BOT_TOKEN",
    "ANTHROPIC_FOUNDRY_RESOURCE", "ANTHROPIC_FOUNDRY_API_KEY", "LLM_HOSTED_MODEL",
    "THALAM_ALERT_EMAIL", "CLAUDE_ORGANIZATION_NAME", "CLAUDE_COUNTRY_CODE", "CLAUDE_INDUSTRY",
}


def _env_example_names() -> set[str]:
    names: set[str] = set()
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        match = re.match(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=", line)
        if match:
            names.add(match.group(1))
    return names


def _names_in_source() -> dict[str, set[str]]:
    """Each environment-shaped string constant, and the files (repo-relative) that hold it."""
    found: dict[str, set[str]] = {}
    for top in SOURCE_ROOTS:
        for path in sorted((ROOT / top).rglob("*.py")):
            if path.name.startswith("test_"):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                        and NAME.match(node.value)):
                    found.setdefault(node.value, set()).add(path.relative_to(ROOT).as_posix())
    return found


def test_every_setting_the_code_reads_is_in_env_example() -> None:
    listed = _env_example_names()
    missing = {
        name: sorted(files) for name, files in _names_in_source().items()
        if name not in listed and name not in NOT_IN_ENV_EXAMPLE and name not in NOT_SETTINGS
    }
    assert not missing, (
        f"read by the code but not in .env.example (K3 change rule): {missing}")


def test_the_scan_finds_every_name_in_k3s_table() -> None:
    found = set(_names_in_source())
    assert K3_TABLE <= found, sorted(K3_TABLE - found)


def test_every_name_in_k3s_table_is_in_env_example_except_the_ci_switch() -> None:
    assert K3_TABLE - _env_example_names() == set(NOT_IN_ENV_EXAMPLE)


def test_the_exceptions_are_still_exceptions() -> None:
    """An entry that is no longer read, or is now listed, should leave the allow-lists."""
    found, listed = set(_names_in_source()), _env_example_names()
    for name in NOT_IN_ENV_EXAMPLE:
        assert name in found, f"{name} is no longer read: remove it from NOT_IN_ENV_EXAMPLE"
        assert name not in listed, f"{name} is now in .env.example: remove it from the list"
    for name in NOT_SETTINGS:
        assert name in found, f"{name} is no longer in the code: remove it from NOT_SETTINGS"
        assert name not in listed, f"{name} is now in .env.example: it is a setting after all"


def test_the_ci_switch_is_set_by_the_test_job() -> None:
    ci: Any = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))
    assert ci["jobs"]["test"]["env"]["THALAM_REQUIRE_DB"] == "1"


def test_every_name_compose_reads_is_in_env_example() -> None:
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    names = set(re.findall(r"(?<!\$)\$\{([A-Z][A-Z0-9_]*)[:}?-]", compose))
    assert names == {"POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"}
    assert names <= _env_example_names()



SPEC_008_NAMES = ("SLACK_APPROVERS", "SLACK_CHANNEL_ID", "APPROVAL_FOUR_EYES",
                  "APPROVAL_REMINDER_MINUTES", "APPROVAL_ESCALATE_MINUTES", "THALAM_ENV",
                  "EXECUTOR_WATCH_SECONDS", "SLACK_APP_TOKEN")


def test_the_slack_approval_names_are_in_k3_and_env_example() -> None:
    k3 = (ROOT / "blueprint" / "contracts" / "K3-settings-by-name.md").read_text(encoding="utf-8")
    missing_k3 = [name for name in SPEC_008_NAMES if f"`{name}`" not in k3]
    missing_env = [name for name in SPEC_008_NAMES if name not in _env_example_names()]
    assert missing_k3 == [] and missing_env == []


def test_env_example_holds_no_real_slack_id_or_channel() -> None:
    """The file is public (CLAUDE.md rule 6): placeholders only, never a real member or channel."""
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert not re.search(r"\bU[A-Z0-9]{8,}\b", text), "a Slack member ID is in .env.example"
    assert not re.search(r"\bC[A-Z0-9]{8,}\b", text), "a Slack channel ID is in .env.example"
    assert not re.search(r"xox[abp]-\d{8,}|xapp-\d-[A-Z0-9]+-\d{6,}", text)


SPEC_009_NAMES = ("READINESS_MAX_AGE_MINUTES", "THALAM_CHECKER_PASSWORD")


def test_the_readiness_names_are_in_k3_and_env_example_with_placeholders_only() -> None:
    k3 = (ROOT / "blueprint" / "contracts" / "K3-settings-by-name.md").read_text(encoding="utf-8")
    assert [n for n in SPEC_009_NAMES if f"`{n}`" not in k3] == []
    assert [n for n in SPEC_009_NAMES if n not in _env_example_names()] == []
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    for name in SPEC_009_NAMES:
        (value,) = [line.split("=", 1)[1].split("#")[0].strip() for line in lines
                    if line.startswith(f"{name}=")]
        assert value in ("", "change-me") or value.isdigit(), f"{name} holds a real value"


def test_k1_k2_and_k9_name_what_spec_009_added() -> None:
    contracts = ROOT / "blueprint" / "contracts"
    k1 = (contracts / "K1-release-graph-schema.md").read_text(encoding="utf-8")
    k2 = (contracts / "K2-database-roles.md").read_text(encoding="utf-8")
    k9 = (contracts / "K9-make-targets.md").read_text(encoding="utf-8")
    assert all(f"`{t}`" in k1 for t in ("check_run", "check_result", "release_evidence"))
    assert "`thalam_checker`, exactly" in k2
    assert "| `check` |" in k9 and "| `seed-evidence` |" in k9


SPEC_010_NAMES = ("NOTES_MAX_AGE_MINUTES", "THALAM_NOTER_PASSWORD")


def test_the_notes_names_are_in_k3_and_env_example_with_placeholders_only() -> None:
    """SPEC-010-R15."""
    k3 = (ROOT / "blueprint" / "contracts" / "K3-settings-by-name.md").read_text(encoding="utf-8")
    assert [n for n in SPEC_010_NAMES if f"`{n}`" not in k3] == []
    assert [n for n in SPEC_010_NAMES if n not in _env_example_names()] == []
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    for name in SPEC_010_NAMES:
        (value,) = [line.split("=", 1)[1].split("#")[0].strip() for line in lines
                    if line.startswith(f"{name}=")]
        assert value in ("", "change-me") or value.isdigit(), f"{name} holds a real value"


def test_k1_k2_and_k9_name_what_spec_010_added() -> None:
    """SPEC-010-R16."""
    contracts = ROOT / "blueprint" / "contracts"
    k1 = (contracts / "K1-release-graph-schema.md").read_text(encoding="utf-8")
    k2 = (contracts / "K2-database-roles.md").read_text(encoding="utf-8")
    k9 = (contracts / "K9-make-targets.md").read_text(encoding="utf-8")
    assert all(f"`{t}`" in k1 for t in ("release_fact", "release_notes", "release_note_line",
                                         "release_note_cite"))
    assert "`thalam_noter`, exactly" in k2
    assert all(f"| `{t}` |" in k9 for t in ("seed-notes-sources", "notes", "calendar"))


def test_the_baseline_lock_is_arch_2_11_and_the_acrs_and_adrs_exist() -> None:
    """SPEC-010-R16; ACR-023 moved the lock on to 2.20 (SPEC-013-R9 amended)."""
    lock = (ROOT / "blueprint" / "BASELINE.lock").read_text(encoding="utf-8")
    assert lock.startswith('version = "ARCH-2.20"')
    assert (ROOT / "blueprint" / "changes"
            / "ACR-019-phase-8-app-alerts-and-retention.md").is_file()
    assert (ROOT / "blueprint" / "changes"
            / "ACR-020-phase-8-access-review.md").is_file()
    assert (ROOT / "blueprint" / "changes"
            / "ACR-021-phase-7-dora-metrics.md").is_file()
    assert (ROOT / "blueprint" / "changes"
            / "ACR-022-phase-5-publish-notes-and-change-windows.md").is_file()
    assert (ROOT / "blueprint" / "changes" / "ACR-023-phase-8-screen-shield.md").is_file()
    assert (ROOT / "blueprint" / "changes" / "ACR-017-phase-7-restore-drill.md").is_file()
    assert (ROOT / "blueprint" / "changes"
            / "ACR-018-phase-7-watcher-reads-the-cluster-prometheus.md").is_file()
    assert (ROOT / "docs" / "adr" / "0029-phase-7-database-dump-to-the-laptop.md").is_file()
    assert (ROOT / "blueprint" / "changes" / "ACR-016-phase-7-flux.md").is_file()
    assert (ROOT / "docs" / "adr" / "0027-phase-7-signed-image-checked-before-the-vm.md").is_file()
    assert (ROOT / "blueprint" / "changes" / "ACR-014-phase-7-full-loop.md").is_file()
    assert (ROOT / "docs" / "adr" / "0026-phase-7-write-tokens-on-the-session-vm.md").is_file()
    assert (ROOT / "blueprint" / "changes" / "ACR-013-phase-7-first-boot.md").is_file()
    assert (ROOT / "docs" / "adr" / "0025-phase-7-one-vm-and-its-brake.md").is_file()
    assert (ROOT / "blueprint" / "changes" / "ACR-012-post-release-watch.md").is_file()
    assert (ROOT / "docs" / "adr" / "0024-phase-6-post-release-watch.md").is_file()
    assert (ROOT / "blueprint" / "changes" / "ACR-011-release-notes.md").is_file()
    assert (ROOT / "docs" / "adr" / "0023-phase-5-notes-and-calendar.md").is_file()
