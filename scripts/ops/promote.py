"""`make promote`: open the pull request that moves what passed staging to prod (SPEC-015-R7).

It refuses without a pass record for the digest staging runs, or if that image's signature does not
verify. It works in a temporary git worktree, so your branch and files are left alone. It never
merges: your merge is the approval. CI runs `prod_problems` on whatever is committed (R8).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import staging
import staging_verify
import tf
import yaml

RELEASE = "deploy/apps/prod/release.yaml"
SOURCE = "deploy/clusters/prod/source.yaml"
COMMIT = re.compile(r"^[0-9a-f]{40}$")
HEADER = "# Written by `make promote` from a staging pass record. Do not edit by hand.\n"


# SPEC-015-R12. The first install pulls images for minutes; Helm's default limit is 5 and Flux does
# not retry by default. Staging's release.yaml carries the same three settings (a test compares).
def _retry() -> dict[str, Any]:
    """A fresh dict each time: a shared one would be written as a YAML alias."""
    return {"strategy": {"name": "RetryOnFailure", "retryInterval": "2m"}}


def prod_files(digest: str, commit: str) -> tuple[str, str]:
    """prod's HelmRelease (the digest) and its second git source (the commit that passed)."""
    release = {
        "apiVersion": "helm.toolkit.fluxcd.io/v2", "kind": "HelmRelease",
        "metadata": {"name": "thalam", "namespace": "flux-system"},
        "spec": {"interval": "5m", "timeout": "15m", "releaseName": "thalam",
                 "targetNamespace": "default",
                 "install": _retry(), "upgrade": _retry(),
                 "chart": {"spec": {"chart": "./deploy/chart", "reconcileStrategy": "Revision",
                                    "sourceRef": {"kind": "GitRepository",
                                                  "name": "thalam-release"}}},
                 "values": {"environment": "prod", "image": {"digest": digest}}}}
    source = {
        "apiVersion": "source.toolkit.fluxcd.io/v1", "kind": "GitRepository",
        "metadata": {"name": "thalam-release", "namespace": "flux-system"},
        "spec": {"interval": "10m", "url": "https://github.com/roshanoommenreji/thalam",
                 "ref": {"commit": commit}}}
    return (HEADER + yaml.safe_dump(release, sort_keys=False),
            HEADER + yaml.safe_dump(source, sort_keys=False))


def record_problems(record: dict[str, Any], digest: str) -> list[str]:
    problems = []
    if record.get("digest") != digest:
        problems.append("the record is for another digest")
    if not COMMIT.match(str(record.get("commit", ""))):
        problems.append("the record names no commit")
    checks = record.get("checks")
    if not isinstance(checks, dict) or set(checks) != set(staging_verify.CHECKS) \
            or not all(value is True for value in checks.values()):
        problems.append("the record does not show every check passing")
    return problems


def _record(records: Path, digest: str) -> dict[str, Any]:
    try:
        file = records / f"{digest.removeprefix('sha256:')}.json"
        return dict(json.loads(file.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return {}


def prod_problems(root: Path) -> list[str]:
    """What is wrong with prod as committed. No prod yet is not wrong."""
    release, source = root / RELEASE, root / SOURCE
    if not release.exists() and not source.exists():
        return []
    try:
        digest = str(yaml.safe_load(release.read_text(encoding="utf-8"))
                     ["spec"]["values"]["image"]["digest"])
        commit = str(yaml.safe_load(source.read_text(encoding="utf-8"))["spec"]["ref"]["commit"])
    except (OSError, KeyError, TypeError, yaml.YAMLError):
        return [f"{RELEASE} and {SOURCE} must name a digest and a commit"]
    record = _record(root / "deploy" / "records", digest)
    if not record:
        return ["no pass record for prod's digest"]
    problems = record_problems(record, digest)
    if record.get("commit") != commit:
        problems.append("prod's commit is not the one that passed")
    return problems


def _staging_digest(ref: str, run: tf.Run, base: dict[str, str]) -> str:
    code, out = run(["git", "show", f"{ref}:{staging.RELEASE}"], base, True)
    if code != 0:
        return ""
    try:
        return str(yaml.safe_load(out)["spec"]["values"]["image"]["digest"])
    except (KeyError, TypeError, yaml.YAMLError):
        return ""


def main(argv: list[str] | None = None, run: tf.Run = tf.real_run,
         records: Path = staging_verify.RECORDS, work: Path | None = None) -> int:
    argparse.ArgumentParser(description="Promote what passed staging (SPEC-015).").parse_args(argv)
    base = dict(os.environ)
    run(["git", "fetch", "--quiet", "origin", "main"], base, True)
    digest = _staging_digest("origin/main", run, base)
    if not staging.DIGEST.match(digest):
        print(f"FAIL  no sha256 digest in {staging.RELEASE} on origin/main")
        return 1
    record = _record(records, digest)
    problems = record_problems(record, digest) if record else [
        "no pass record for the digest staging runs: `make staging-verify` writes it"]
    commit = str(record.get("commit", ""))
    if not problems:
        if run(["git", "merge-base", "--is-ancestor", commit, "origin/main"], base, True)[0] != 0:
            problems.append("the commit that passed is not on main")
        elif _staging_digest(commit, run, base) != digest:
            problems.append("that commit did not name this digest")
        elif not staging._verified(digest, run, base):
            problems.append("the image's signature does not verify")
    if problems:
        print("REFUSED  " + "; ".join(problems))
        return 1
    return _open_pull_request(digest, commit, record, run, base, work)


def _open_pull_request(digest: str, commit: str, record: dict[str, Any], run: tf.Run,
                       base: dict[str, str], work: Path | None) -> int:
    short = digest.removeprefix("sha256:")[:12]
    branch = f"chore/THL-8-promote-{short}"
    title = f"chore: THL-8 promote {short} to prod"
    folder = work or Path(tempfile.mkdtemp(prefix="thalam-promote-")) / "tree"
    release, source = prod_files(digest, commit)
    files = {RELEASE: release, SOURCE: source,
             f"deploy/records/{digest.removeprefix('sha256:')}.json":
                 json.dumps(record, indent=2) + "\n"}
    body = (f"Image `{digest}`\nRelease commit `{commit}`\nPassed staging {record.get('time')}.\n\n"
            "Merging this is the approval to run it in prod.")
    steps: list[list[str]] = []
    code = run(["git", "worktree", "add", "--quiet", "-b", branch, str(folder), "origin/main"],
               base, False)[0]
    if code == 0:
        for name, text in files.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8", newline="\n")
        steps = [["git", "-C", str(folder), "add", *files],
                 ["git", "-C", str(folder), "commit", "--quiet", "-m", title],
                 ["git", "-C", str(folder), "push", "--quiet", "-u", "origin", branch],
                 ["gh", "pr", "create", "--base", "main", "--head", branch,
                  "--title", title, "--body", body]]
        for step in steps:
            code = run(step, base, False)[0]
            if code != 0:
                break
        run(["git", "worktree", "remove", "--force", str(folder)], base, False)
        if work is None:
            shutil.rmtree(folder.parent, ignore_errors=True)
    if code != 0:
        print(f"FAIL  the pull request was not opened; check for a branch named {branch}")
        return 1
    print("OPENED  review it and merge it to approve. Nothing was merged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
