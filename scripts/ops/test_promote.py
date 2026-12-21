"""`make promote` and what CI accepts as prod (SPEC-015-R7, R8, R9)."""
# covers: SPEC-015-R7, SPEC-015-R8, SPEC-015-R9

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import azure_cli
import promote
import pytest
import staging_verify
import yaml

COMMIT = "a" * 40
DIGEST = "sha256:" + "b" * 64
STAGING = f"spec:\n  values:\n    image:\n      digest: {DIGEST}\n"


def _record(**change: Any) -> dict[str, Any]:
    return {"digest": DIGEST, "commit": COMMIT, "time": "2026-12-19T00:00:00Z",
            "checks": {name: True for name in staging_verify.CHECKS}, **change}


class Git:
    def __init__(self, work: Path) -> None:
        self.calls: list[list[str]] = []
        self.work = work
        self.written: dict[str, str] = {}
        self.on_main, self.signed, self.staging = 0, 0, STAGING

    def __call__(self, args: list[str], env: dict[str, str], capture: bool) -> tuple[int, str]:
        self.calls.append(args)
        if args[0] == "gh" and args[1] == "attestation":
            return self.signed, ""
        if args[:2] == ["git", "merge-base"]:
            return self.on_main, ""
        if args[:2] == ["git", "show"]:
            return 0, self.staging
        if "commit" in args:  # what the commit would hold, before the folder is removed
            self.written = {p.relative_to(self.work).as_posix(): p.read_text(encoding="utf-8")
                            for p in self.work.rglob("*") if p.is_file()}
        return 0, ""


def _promote(tmp_path: Path, record: dict[str, Any] | None, **git: Any) -> tuple[int, Git]:
    records = tmp_path / "records"
    records.mkdir()
    if record is not None:
        (records / f"{'b' * 64}.json").write_text(json.dumps(record), encoding="utf-8")
    fake = Git(tmp_path / "work")
    for name, value in git.items():
        setattr(fake, name, value)
    code = promote.main([], run=fake, records=records, work=tmp_path / "work")
    return code, fake


def test_it_opens_a_pull_request_that_pins_digest_and_commit(tmp_path: Path) -> None:
    code, git = _promote(tmp_path, _record())
    assert code == 0
    assert set(git.written) == {"deploy/apps/prod/release.yaml",
                                "deploy/clusters/prod/source.yaml",
                                f"deploy/records/{'b' * 64}.json"}
    release = yaml.safe_load(git.written["deploy/apps/prod/release.yaml"])["spec"]
    assert release["values"] == {"environment": "prod", "image": {"digest": DIGEST}}
    assert release["chart"]["spec"]["sourceRef"]["name"] == "thalam-release"
    # covers: SPEC-015-R12 (a promotion must not drop the retries)
    assert release["timeout"] == "15m"
    assert release["install"]["strategy"] == {"name": "RetryOnFailure", "retryInterval": "2m"}
    assert release["upgrade"]["strategy"] == {"name": "RetryOnFailure", "retryInterval": "2m"}
    assert "&" not in git.written["deploy/apps/prod/release.yaml"]  # no YAML anchors or aliases
    source = yaml.safe_load(git.written["deploy/clusters/prod/source.yaml"])["spec"]
    assert source["ref"] == {"commit": COMMIT} and "secretRef" not in source
    assert any(a[:3] == ["gh", "pr", "create"] for a in git.calls)
    assert not any("merge" in a for a in git.calls if a[0] == "gh")
    # The person's own folder and branch are left alone.
    assert not any(a[:2] in (["git", "switch"], ["git", "checkout"]) for a in git.calls)


@pytest.mark.parametrize("record,git", [
    (None, {}),
    (_record(digest="sha256:" + "c" * 64), {}),
    (_record(commit="main"), {}),
    (_record(checks={name: True for name in staging_verify.CHECKS[1:]}), {}),
    (_record(checks={**{n: True for n in staging_verify.CHECKS}, "chat answers": False}), {}),
    (_record(), {"on_main": 1}),
    (_record(), {"signed": 1}),
    (_record(), {"staging": "spec: {}\n"}),
], ids=["no record", "another digest", "not a commit", "a check missing", "a check failed",
        "commit not on main", "signature does not verify", "commit ran another digest"])
def test_it_opens_nothing_without_a_matching_pass(tmp_path: Path, record: dict[str, Any] | None,
                                                  git: dict[str, Any]) -> None:
    code, fake = _promote(tmp_path, record, **git)
    assert code == 1
    assert not any(a[:2] == ["git", "push"] or a[:3] == ["gh", "pr", "create"]
                   for a in fake.calls)


def test_what_is_committed_as_prod_has_its_pass_record() -> None:
    # covers: SPEC-015-R8: this is the CI gate, in the required `test` check
    assert promote.prod_problems(azure_cli.ROOT) == []


def test_the_gate_fails_prod_without_a_record(tmp_path: Path) -> None:
    # covers: SPEC-015-R8
    release, source = promote.prod_files(DIGEST, COMMIT)
    for name, text in (("apps/prod/release.yaml", release), ("clusters/prod/source.yaml", source)):
        (tmp_path / "deploy" / name).parent.mkdir(parents=True)
        (tmp_path / "deploy" / name).write_text(text, encoding="utf-8")
    assert promote.prod_problems(tmp_path)
    records = tmp_path / "deploy" / "records"
    records.mkdir()
    (records / f"{'b' * 64}.json").write_text(json.dumps(_record()), encoding="utf-8")
    assert promote.prod_problems(tmp_path) == []
    (records / f"{'b' * 64}.json").write_text(json.dumps(_record(commit="f" * 40)),
                                              encoding="utf-8")
    assert promote.prod_problems(tmp_path)


def test_prod_takes_the_platform_and_chart_from_the_pinned_commit() -> None:
    # covers: SPEC-015-R9
    path = azure_cli.ROOT / "deploy" / "clusters" / "prod" / "steps.yaml"
    steps = {d["metadata"]["name"]: d["spec"]
             for d in yaml.safe_load_all(path.read_text(encoding="utf-8"))}
    assert steps["kyverno"]["sourceRef"]["name"] == "thalam-release"
    assert steps["policy"]["sourceRef"]["name"] == "thalam-release"
    assert steps["app"]["sourceRef"]["name"] == "thalam"  # the digest, as merged
    assert [d["name"] for d in steps["app"]["dependsOn"]] == ["policy"]
