# covers: SPEC-007-R14
"""K9: the Makefile's targets are the developer command line, pinned as they are today.

Nothing tested the Makefile, so a target could be renamed (CI calls `lint` and `uv sync --locked
--all-extras` by name, and the labs tell people to type the rest) or start reading `.env` into a
shell with no test failing. This parses the Makefile as text; it runs no target.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAKEFILE = (ROOT / "Makefile").read_text(encoding="utf-8")

# K9's table, in its order.
K9_TARGETS = (
    "help", "sync", "lint", "test", "hooks", "secrets-scan", "sandboxes", "db-up", "db-down",
    "migrate", "db-roles", "load", "ask", "chat", "evals", "guardrails-plan",
    "guardrails-apply", "foundry-up", "foundry-down", "foundry-status", "azure-sweep",
    "dashboard", "dashboard-azure", "jira-csv", "jira-check", "screen-models",
    "shield-record", "web",
    "web-build", "web-test", "snow-seed", "snow-check",
    "kb-load", "kb-check",
    "proposals", "decide", "executor", "executor-live", "executor-watch", "approver",
    "opa-install", "policy-test",
    "seed-evidence", "check",
    "seed-notes-sources", "notes", "calendar",
    "fake-service", "watch-up", "deploy", "watch",
    "vault-push", "staging-up", "staging-down",
    "staging-run", "staging-degrade", "staging-recover", "staging-records", "staging-live",
    "staging-dry", "staging-verify", "promote", "prod-up", "staging-restore", "retention",
    "access-review",
    "dora",
)
# ACR-008 added the last six, with SPEC-007; ACR-009 adds `approver` (and `executor-watch`);
# ACR-010 adds `seed-evidence` and `check`; ACR-011 adds `seed-notes-sources`, `notes` and
# `calendar`; ACR-012 adds `fake-service`, `watch-up`, `deploy` and `watch`; ACR-013 adds
# `vault-push`, `staging-up` and `staging-down`; ACR-014 the six session commands; ACR-016
# `staging-verify`; ACR-017 `staging-restore`; ACR-019 `retention`; ACR-020 `access-review`;
# ACR-021 `dora`.
# `load` joined K9 with ACR-001 (ARCH-1.1), `ask` with ACR-002 (ARCH-1.2), `chat` and `evals` with
# ACR-004. A new target is free
# to add (K9's change rule) but must be added to K9 and to K9_TARGETS in the same PR.
# K9 rule 3: the allow and ask lists in .claude/settings.json name targets the Makefile lacks.
STALE_IN_SETTINGS = {"up", "down", "nuke", "lab-up"}


def _phony() -> list[str]:
    return [name for line in MAKEFILE.splitlines() if line.startswith(".PHONY:")
            for name in line.removeprefix(".PHONY:").split()]


def _rules() -> dict[str, str]:
    """Each target defined as `name: ...` at the start of a line, and the rest of that line."""
    return {m.group(1): m.group(2) for m in
            re.finditer(r"^([a-zA-Z_-]+):(?!=)(.*)$", MAKEFILE, re.MULTILINE)}


def _recipe(target: str) -> list[str]:
    """The tab-indented lines under a target, in order."""
    lines = MAKEFILE.splitlines()
    start = next(i for i, line in enumerate(lines) if re.match(rf"^{re.escape(target)}:", line))
    recipe = []
    for line in lines[start + 1:]:
        if not line.startswith("\t"):
            break
        recipe.append(line.strip())
    return recipe


def test_phony_targets_match_the_documented_list() -> None:
    phony = _phony()
    assert len(phony) == len(set(phony)), "a target is declared .PHONY twice"
    assert set(K9_TARGETS) - set(phony) == set(), "removing or renaming a target is an ACR (K9)"
    unexpected = set(phony) - set(K9_TARGETS)
    assert unexpected == set(), f"new target(s) {sorted(unexpected)}: add to K9 and K9_TARGETS"


def test_k9_lists_sixty_seven_distinct_targets() -> None:
    assert len(K9_TARGETS) == len(set(K9_TARGETS)) == 67


def test_every_phony_target_has_a_rule_and_every_rule_is_phony() -> None:
    assert set(_rules()) == set(_phony())


def test_every_target_has_a_help_comment_so_make_help_lists_it() -> None:
    # The `help` recipe's awk matches /^[a-zA-Z_-]+:.*?##/ : a target without `##` is not listed.
    listed = {name for name, rest in _rules().items() if "##" in rest}
    assert listed == set(_phony())
    for name, rest in _rules().items():
        assert rest.partition("##")[2].strip(), f"{name} has an empty help comment"


def test_help_is_the_default_goal_and_the_shell_is_bash() -> None:
    assert re.search(r"^\.DEFAULT_GOAL := help$", MAKEFILE, re.MULTILINE)
    assert re.search(r"^SHELL := /bin/bash$", MAKEFILE, re.MULTILINE)


def test_ci_depends_on_sync_and_lint_by_name() -> None:
    assert _recipe("sync") == ["uv sync --locked --all-extras"]
    assert _recipe("lint") == [
        "uv run ruff check services scripts infra migrations evals",
        "uv run mypy services scripts/dev scripts/ops scripts/tracking "
        "infra/modules/azure-guardrails evals/chat evals/screen evals/redteam",
    ]


def test_test_runs_pytest_then_the_spec_coverage_table() -> None:
    assert _recipe("test") == ["uv run pytest -q", "uv run python scripts/dev/spec_coverage.py"]


def test_the_database_targets_call_what_k9_says() -> None:
    assert _recipe("db-up") == ["docker compose up -d --wait postgres"]
    assert _recipe("db-down") == ["docker compose down"]
    assert _recipe("migrate") == ["uv run alembic upgrade head"]
    assert _recipe("db-roles") == ["uv run python scripts/ops/db_roles.py"]


def test_the_azure_targets_call_the_scripts_k9_names() -> None:
    assert _recipe("guardrails-plan") == ["uv run python scripts/ops/tf.py plan"]
    assert _recipe("guardrails-apply") == ["uv run python scripts/ops/tf.py apply"]
    assert _recipe("foundry-up") == ["uv run python scripts/ops/foundry_park.py up"]
    assert _recipe("foundry-down") == ["uv run python scripts/ops/foundry_park.py down"]
    assert _recipe("foundry-status") == ["uv run python scripts/ops/foundry_park.py status"]
    assert _recipe("azure-sweep") == ["uv run python scripts/ops/azure_sweep.py $(ARGS)"]
    assert _recipe("sandboxes") == ["uv run python scripts/dev/check_sandboxes.py"]


def test_the_secrets_scan_fails_when_gitleaks_is_missing() -> None:
    recipe = " ".join(_recipe("secrets-scan"))
    assert "command -v gitleaks" in recipe and "exit 1" in recipe
    assert "gitleaks git --config .gitleaks.toml --redact" in recipe


def test_no_target_sources_dotenv() -> None:
    """K9 rule 1 and K3: .env is read by Python scripts for the names they need, never exported
    into a shell. Comments and help text may mention it; no command may."""
    code = [re.sub(r"#.*", "", line) for line in MAKEFILE.splitlines()]
    assert not [line for line in code if ".env" in line], "a command or variable names .env"
    commands = "\n".join(code)
    for pattern in (r"^\s*-?include\b", r"^\s*export\b", r"\bsource\b", r"set\s+-a",
                    r"--env-file", r"^\s*\.\s+\S"):
        assert not re.search(pattern, commands, re.MULTILINE), pattern


# ---- K9 rule 2 and 3: .claude/settings.json ----------------------------------------------------


def _make_rules(kind: str) -> set[str]:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    rules = settings["permissions"][kind]
    return {m.group(1) for rule in rules if (m := re.match(r"^Bash\(make ([\w-]+)", rule))}


def test_cloud_creating_targets_ask_and_the_safe_ones_are_allowed() -> None:
    ask, allow = _make_rules("ask"), _make_rules("allow")
    assert {"guardrails-apply", "foundry-up", "executor-live", "executor-watch", "approver"} <= ask
    assert {"foundry-down", "azure-sweep", "guardrails-plan"} <= allow
    asked_first = {"guardrails-apply", "foundry-up", "executor-live", "executor-watch", "approver"}
    assert not asked_first & allow


def test_settings_name_only_real_targets_plus_the_known_stale_ones() -> None:
    named = _make_rules("ask") | _make_rules("allow")
    assert named - set(_phony()) == STALE_IN_SETTINGS


def test_executor_watch_recipe_is_live_and_is_not_allowed_without_asking() -> None:
    # covers: SPEC-008-R10
    recipe = (ROOT / "Makefile").read_text(encoding="utf-8")
    block = recipe[recipe.index("executor-watch:"):].split("\n\n")[0]
    assert "EXECUTOR_MODE=live" in block and "--watch" in block
    assert "executor-watch" in _make_rules("ask") and "executor-watch" not in _make_rules("allow")
