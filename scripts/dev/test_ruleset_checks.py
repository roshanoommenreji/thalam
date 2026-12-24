"""K10: the six checks the ruleset requires on `main` are job names in the workflows.

GitHub matches a required check by the name a job reports. Rename a job and the ruleset keeps
asking for a name that no longer runs: the check is silently un-required. Nothing compared the two
files, so this does. It reads `.github/rulesets/main.json` and the two workflow files as data; the
live ruleset on GitHub is not read (K10 marks that UNCONFIRMED).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
RULESET = json.loads((ROOT / ".github" / "rulesets" / "main.json").read_text(encoding="utf-8"))
REQUIRED = ["lint", "test", "secrets", "codeql (python)", "codeql (actions)", "evals"]
EXPRESSION = re.compile(r"\$\{\{\s*matrix\.(\w+)\s*\}\}")


def _workflow(name: str) -> dict[str, Any]:
    data = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _fill(name: str, entry: dict[str, Any]) -> str:
    return EXPRESSION.sub(lambda match: str(entry[match.group(1)]), name)


def _job_names(workflow: dict[str, Any]) -> set[str]:
    """What each job reports: its `name` (else its key), with `${{ matrix.x }}` filled in once
    per `include` entry, as GitHub does."""
    names: set[str] = set()
    for key, job in workflow["jobs"].items():
        name = str(job.get("name", key))
        matrix = job.get("strategy", {}).get("matrix", {})
        entries = matrix.get("include") or [
            {axis: value} for axis, values in matrix.items() if axis != "include"
            for value in values] or [{}]
        for entry in entries:
            names.add(_fill(name, entry))
    return names


def _rule(kind: str) -> dict[str, Any]:
    (found,) = [rule for rule in RULESET["rules"] if rule["type"] == kind]
    rule: dict[str, Any] = found
    return rule


def _required_contexts() -> list[str]:
    checks = _rule("required_status_checks")["parameters"]["required_status_checks"]
    return [check["context"] for check in checks]


def test_the_ruleset_requires_exactly_the_six_checks_in_k10() -> None:
    assert _required_contexts() == REQUIRED


def test_required_checks_in_the_ruleset_are_jobs_in_the_workflows() -> None:
    reported = _job_names(_workflow("ci.yml")) | _job_names(_workflow("codeql.yml"))
    assert set(_required_contexts()) - reported == set(), sorted(reported)


def test_each_required_check_comes_from_the_workflow_k10_names() -> None:
    ci, codeql = _job_names(_workflow("ci.yml")), _job_names(_workflow("codeql.yml"))
    assert {"lint", "test", "secrets"} <= ci
    assert {"codeql (python)", "codeql (actions)"} <= codeql
    assert not {"codeql (python)", "codeql (actions)"} & ci


def test_the_workflow_job_names_are_the_short_names_not_the_job_keys_alone() -> None:
    # K10: "Job names are short on purpose". ci.yml gives each job an explicit `name`.
    for key, job in _workflow("ci.yml")["jobs"].items():
        assert job["name"] == key or "${{ matrix." in job["name"], key  # a matrix names its legs


def test_every_required_check_comes_from_github_actions() -> None:
    # integration_id 15368 is GitHub Actions; a check name alone could be satisfied by any app.
    checks = _rule("required_status_checks")["parameters"]["required_status_checks"]
    assert {check["integration_id"] for check in checks} == {15368}


def test_the_ruleset_k10_rules_hold() -> None:
    assert RULESET["enforcement"] == "active"
    assert RULESET["target"] == "branch"
    assert RULESET["bypass_actors"] == []
    assert RULESET["conditions"]["ref_name"] == {"include": ["~DEFAULT_BRANCH"], "exclude": []}
    types = sorted(rule["type"] for rule in RULESET["rules"])
    assert types == sorted(["deletion", "non_fast_forward", "required_linear_history",
                            "pull_request", "required_status_checks"])
    pull_request = _rule("pull_request")["parameters"]
    assert pull_request["allowed_merge_methods"] == ["squash"]
    assert pull_request["required_approving_review_count"] == 0


def test_the_lint_job_runs_make_lint_after_a_locked_sync() -> None:
    steps = _workflow("ci.yml")["jobs"]["lint"]["steps"]
    runs = [step["run"] for step in steps if "run" in step]
    assert runs[0] == "uv sync --locked --all-extras"
    assert runs[1] == "make lint"
    assert "scripts/dev/check_commits.py" in runs[2]


def test_the_test_job_runs_alembic_then_the_roles_then_pytest() -> None:
    steps = _workflow("ci.yml")["jobs"]["test"]["steps"]
    runs = [step["run"] for step in steps if "run" in step]
    order = ["uv run alembic upgrade head", "uv run alembic check",
             "uv run alembic downgrade base && uv run alembic upgrade head",
             "uv run python scripts/ops/db_roles.py", "uv run pytest -ra"]
    assert [run for run in runs if run in order] == order
    assert runs[-1] == "uv run python scripts/dev/spec_coverage.py"


def test_the_workflows_pin_actions_to_full_commit_shas() -> None:
    for name in ("ci.yml", "codeql.yml"):
        for job in _workflow(name)["jobs"].values():
            for step in job["steps"]:
                if "uses" in step:
                    assert re.search(r"@[0-9a-f]{40}$", step["uses"]), (name, step["uses"])
