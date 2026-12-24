"""The evals job is split in four and skipped when nothing it depends on changed (ADR-0032)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("evals_conftest", ROOT / "evals" / "conftest.py")
assert spec and spec.loader
conftest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(conftest)


def test_every_case_lands_in_exactly_one_shard() -> None:
    cases = [f"case-{n}" for n in range(23)]
    seen: list[str] = []
    for shard in range(1, 5):
        kept, dropped = conftest.pick(cases, shard, 4)
        assert sorted(kept + dropped) == sorted(cases)
        seen += kept
    assert sorted(seen) == sorted(cases)
    assert conftest.pick(cases, 1, 1) == (cases, [])  # unset or one shard runs everything


def test_the_workflow_shards_the_evals_and_gates_them_on_the_changes_job() -> None:
    jobs: dict[str, Any] = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))["jobs"]
    shards = jobs["evals-shards"]
    assert shards["needs"] == "changes"
    assert shards["strategy"]["matrix"]["shard"] == [1, 2, 3, 4]
    assert shards["env"]["EVAL_SHARDS"] == "4"
    assert shards["timeout-minutes"] <= 30
    gate = jobs["evals"]  # the name the ruleset on main requires
    assert gate["name"] == "evals" and gate["if"] == "${{ always() }}"
    assert set(gate["needs"]) == {"changes", "evals-shards"}
    assert "changes" in jobs and jobs["changes"]["outputs"]["evals"]
    run = "\n".join(str(step.get("run", "")) for step in jobs["changes"]["steps"])
    assert 'EVENT" = "pull_request"' in run  # main and manual runs take the full path
