"""`make staging-verify`: check the running staging, and record that this image passed (SPEC-015).

A record is written only when every check passes. It names the image digest and the git commit Flux
applied, which is what `make promote` moves to prod. It holds no name and no address, because it is
committed.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import azure_cli
import staging
import tf
import yaml
from staging_ssh import KUBECTL, Ssh, Vm, connect, real_ssh

RECORDS = azure_cli.ROOT / "deploy" / "records"
OURS = "ghcr.io/roshanoommenreji/thalam@"
REVISION = re.compile(r"^main@sha1:([0-9a-f]{40})$")
STEPS = {"thalam", "kyverno", "policy", "app"}
NEEDED = {"gateway", "approver", "executor"}
# Every check, by name. A record is only a pass if it shows all of these (`make promote`).
CHECKS = ("flux ready", "every step ran", "commit is on main", "chart is that commit",
          "running the digest git names", "deployments available", "database seeded",
          "signature rule installed", "chat answers", "signature verifies")
# The alert loop writes a heartbeat row every round (SPEC-019-R5): a broken loop would look like a
# quiet app, so an old or missing row fails the check. Run as the database's own admin.
HEARTBEAT = (f"{KUBECTL} exec deploy/postgres -- sh -c 'psql -At -U \"$POSTGRES_USER\" "
             "-d \"$POSTGRES_DB\" -c \"SELECT count(*) FROM alert_state WHERE rule = "
             # `\$\$` so the container's shell passes a literal `$$` quote to Postgres, not its PID
             "\\$\\$heartbeat\\$\\$ AND at > now() - interval \\$\\$15 minutes\\$\\$\"'")
HEALTH = ("python -c \"import urllib.request as u; "
          "u.urlopen('http://127.0.0.1:8000/healthz', timeout=10)\"")


def _items(vm: Vm, command: str) -> list[dict[str, Any]]:
    code, out = vm(f"{KUBECTL} get {command} -o json")
    if code != 0:
        return []
    try:
        return list(json.loads(out)["items"])
    except (ValueError, KeyError, TypeError):
        return []


def _ready(item: dict[str, Any]) -> bool:
    conditions = item.get("status", {}).get("conditions", [])
    return any(c.get("type") == "Ready" and c.get("status") == "True" for c in conditions)


def _commit(flux: list[dict[str, Any]]) -> str:
    """The one commit every Flux step applied; empty if they differ or cannot be read."""
    found = set()
    for item in flux:
        status = item.get("status", {})
        if item["kind"] == "GitRepository":
            found.add(status.get("artifact", {}).get("revision", ""))
        elif item["kind"] == "Kustomization":
            found.add(status.get("lastAppliedRevision", ""))
    match = REVISION.match(found.pop()) if len(found) == 1 else None
    return match.group(1) if match else ""


def _digest_at(commit: str, run: tf.Run, base: dict[str, str]) -> str:
    code, out = run(["git", "show", f"{commit}:{staging.RELEASE}"], base, True)
    if code != 0:
        return ""
    try:
        digest = str(yaml.safe_load(out)["spec"]["values"]["image"]["digest"])
    except (KeyError, TypeError, yaml.YAMLError):
        return ""
    return digest if staging.DIGEST.match(digest) else ""


def _images(work: list[dict[str, Any]]) -> set[str]:
    containers = [c for item in work
                  for c in item["spec"]["template"]["spec"]["containers"]]
    return {c["image"] for c in containers if c["image"].startswith(OURS)}


def _fresh(vm: Vm) -> bool:
    code, out = vm(HEARTBEAT)
    return code == 0 and out.strip() == "1"


def checks(vm: Vm, run: tf.Run, base: dict[str, str]) -> tuple[str, str, dict[str, bool]]:
    flux = _items(vm, "gitrepositories,kustomizations,helmreleases -n flux-system")
    work = _items(vm, "deploy,job -n default")
    commit = _commit(flux)
    run(["git", "fetch", "--quiet", "origin", "main"], base, True)
    on_main = bool(commit) and run(
        ["git", "merge-base", "--is-ancestor", commit, "origin/main"], base, True)[0] == 0
    digest = _digest_at(commit, run, base) if on_main else ""

    releases = [i for i in flux if i["kind"] == "HelmRelease" and i["metadata"]["name"] == "thalam"]
    history = releases[0].get("status", {}).get("history", []) if releases else []
    chart = str(history[0].get("chartVersion", "")) if history else ""
    deployments = {i["metadata"]["name"]: i for i in work if i["kind"] == "Deployment"}
    seed = [i for i in work if i["kind"] == "Job" and i["metadata"]["name"].startswith("seed-")
            and digest and i["metadata"]["name"] == f"seed-{digest[7:15]}"]

    return commit, digest, {
        "flux ready": bool(flux) and all(map(_ready, flux)),
        "every step ran": STEPS <= {i["metadata"]["name"] for i in flux
                                    if i["kind"] == "Kustomization"},
        "commit is on main": on_main,
        "chart is that commit": bool(commit) and chart.endswith(f"+{commit[:12]}"),
        "running the digest git names": bool(digest) and _images(work) == {OURS + digest},
        "deployments available": NEEDED <= set(deployments) and all(
            d.get("status", {}).get("availableReplicas") == d["spec"]["replicas"]
            for d in deployments.values()),
        "database seeded": bool(seed) and seed[0].get("status", {}).get("succeeded") == 1,
        "signature rule installed": vm(
            f"{KUBECTL} get imagevalidatingpolicy thalam-image-signed -o name")[0] == 0,
        "chat answers": vm(f"{KUBECTL} exec deploy/gateway -- {HEALTH}")[0] == 0,
        "signature verifies": bool(digest) and staging._verified(digest, run, base),
    }


def main(run: tf.Run = tf.real_run, ssh: Ssh = real_ssh, env: dict[str, str] | None = None,
         folder: Path = RECORDS) -> int:
    values = azure_cli.read_env() if env is None else env
    vm = connect(values, run, ssh)
    if vm is None:
        return 1
    commit, digest, results = checks(vm, run, dict(os.environ))
    # Checked and printed like the others, but not in the record: `make promote` reads a record for
    # its CHECKS, and a new name would make every earlier record look incomplete.
    live = {"alerts running": _fresh(vm)}
    for name, passed in {**results, **live}.items():
        print(f"{'PASS' if passed else 'FAIL'}  {name}")
    if not (all(results.values()) and all(live.values())):
        print("NOT PASSED  no record written")
        return 1
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{digest.removeprefix('sha256:')}.json"
    record = {"digest": digest, "commit": commit, "checks": results,
              "time": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
    file.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"PASSED  record written to deploy/records/{file.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
