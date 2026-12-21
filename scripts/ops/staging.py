"""`make staging-up` and `make staging-down`: the session's VM (SPEC-012-R3).

`up` refuses unless every guardrail holds, as `make foundry-up` does, and the image that `main`
names verifies, then applies infra/envs/azure-staging; Flux on the VM installs the app (SPEC-015).
`down` destroys that root only: the guardrails and the vault are in another state file and are not
touched. Both are safe to repeat. Nothing secret is printed; the VM's address is shown so you can
reach it, and is never written to a file in git.

From .env: KEY_VAULT_NAME, STAGING_SSH_FROM (your address as x.x.x.x/32) and STAGING_SSH_KEY
(default ~/.ssh/thalam_staging). The image digest is in deploy/apps/staging/release.yaml.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import azure_cli
import tf
import yaml
from azure_cli import Runner

if TYPE_CHECKING:
    from staging_ssh import Ssh

CHDIR = "-chdir=infra/envs/azure-staging"
RELEASE = "deploy/apps/staging/release.yaml"
PROD_RELEASE = "deploy/apps/prod/release.yaml"  # written by `make promote`
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")


def _one_address(value: str) -> bool:
    try:
        return ipaddress.IPv4Network(value).prefixlen == 32 and value.endswith("/32")
    except ValueError:
        return False


def _child(run: tf.Run, base: dict[str, str], values: dict[str, str]) -> dict[str, str] | None:
    code, sub = run(["az", "account", "show", "--query", "id", "-o", "tsv"], base, True)
    if code != 0 or not sub.strip():
        print("FAIL  no Azure login: run `az login` first")
        return None
    return {**base, "ARM_SUBSCRIPTION_ID": sub.strip(),
            **{f"TF_VAR_{k}": v for k, v in values.items()}}


def _key(env: dict[str, str]) -> Path:
    return Path(env.get("STAGING_SSH_KEY") or "~/.ssh/thalam_staging").expanduser()


def _verified(digest: str, run: tf.Run, base: dict[str, str]) -> bool:
    """GitHub's signed build record: this digest was built by images.yml, on main (SPEC-014-R6).

    No record, no network, no `gh` or no login all end the same way: not verified.
    """
    values = azure_cli.ROOT / "deploy" / "chart" / "values.yaml"
    image = yaml.safe_load(values.read_text(encoding="utf-8"))["image"]["repository"]
    repo = image.removeprefix("ghcr.io/")
    try:
        code, _ = run(["gh", "attestation", "verify", f"oci://{image}@{digest}", "--repo", repo,
                       "--signer-workflow", f"{repo}/.github/workflows/images.yml",
                       "--source-ref", "refs/heads/main"], base, True)
    except OSError:
        return False
    return code == 0


def vm_cluster(run: tf.Run, base: dict[str, str]) -> str | None:
    """Which environment the VM that exists is: "staging", "prod", "" for no VM, or None when
    Azure cannot say. A VM from before the tag counts as staging."""
    code, out = run(["az", "vm", "list", "--resource-group",
                     azure_cli.load_numbers()["resource_group"], "--query", "[].tags.cluster",
                     "-o", "tsv"], base, True)
    if code != 0:
        return None
    found = out.split()
    return ("staging" if found[0] == "None" else found[0]) if found else ""


def _digest_on_main(run: tf.Run, base: dict[str, str], release: str) -> str:
    """The digest Flux will install: the one on `main`, not the one in this folder (SPEC-015)."""
    for args in (["git", "fetch", "--quiet", "origin", "main"],
                 ["git", "show", f"origin/main:{release}"]):
        code, out = run(args, base, True)
        if code != 0:
            return ""
    try:
        return str(yaml.safe_load(out)["spec"]["values"]["image"]["digest"])
    except (KeyError, TypeError, yaml.YAMLError):
        return ""


def up(env: dict[str, str], run: tf.Run, runner: Runner, base: dict[str, str],
       cluster: str = "staging") -> int:
    release = RELEASE if cluster == "staging" else PROD_RELEASE
    vault = env.get("KEY_VAULT_NAME", "")
    source = env.get("STAGING_SSH_FROM", "")
    key = _key(env)
    public = Path(f"{key}.pub")
    problems = []
    if not azure_cli.RESOURCE_NAME.match(vault):
        problems.append("KEY_VAULT_NAME")
    if not _one_address(source):
        problems.append("STAGING_SSH_FROM (your address, ending /32)")
    if problems:
        print("FAIL  set in .env: " + ", ".join(problems))
        return 1
    if not public.is_file():
        print(f"FAIL  no SSH key: run `ssh-keygen -t ed25519 -f {key}`")
        return 1
    results = azure_cli.guardrails(runner, azure_cli.load_numbers())
    for result in results:
        print(result.line())
    if not all(r.ok for r in results):
        print("REFUSED  no VM until every guardrail holds")
        return 1
    running = vm_cluster(run, base)
    if running not in ("", cluster):
        print(f"REFUSED  a {running} VM exists; delete it first (`make staging-down`)"
              if running else "REFUSED  could not tell whether a VM exists")
        return 1
    digest = _digest_on_main(run, base, release)
    if not DIGEST.match(digest):
        print(f"FAIL  no sha256 digest in {release} on origin/main"
              + (" (nothing promoted yet?)" if cluster == "prod" else ""))
        return 1
    if not _verified(digest, run, base):
        print("REFUSED  the image did not verify as built by images.yml on main. Check "
              f"{release} and `gh auth status`; Lab 13 shows the check by hand")
        return 1
    print("PASS  image: built by images.yml on main")
    child = _child(run, base, {"key_vault_name": vault, "ssh_from": source, "cluster": cluster,
                               "ssh_public_key": public.read_text(encoding="utf-8").strip()})
    if child is None:
        return 1
    for step in (["init", "-input=false"], ["apply", "-input=false", "-auto-approve"]):
        code, _ = run(["terraform", CHDIR, *step], child, False)
        if code != 0:
            return code
    code, address = run(["terraform", CHDIR, "output", "-raw", "public_ip"], child, True)
    if code == 0:
        print("UP. In a few minutes, open the tunnel and then http://localhost:8000:\n"
              # -t: a dropped connection then ends the port-forward on the VM too, so the port
              # is free for the next one.
              f"  ssh -t -i {key} -L 8000:127.0.0.1:8000 thalam@{address.strip()} "
              "sudo k3s kubectl port-forward deploy/gateway 8000:8000")
    return code


def _saved(env: dict[str, str], run: tf.Run, base: dict[str, str], ssh: Ssh | None) -> bool:
    """The database is on the laptop, or there is no VM to save (SPEC-016-R1, R2)."""
    import staging_backup  # imported here: it needs staging_ssh, which needs this module
    from staging_ssh import real_ssh

    running = vm_cluster(run, base)
    if running is None:
        print("REFUSED  could not tell whether a VM exists, so nothing was saved or deleted. "
              "Repeat, or `--no-dump` to delete anyway")
        return False
    if running == "":
        return True
    if staging_backup.dump(env, run, ssh or real_ssh, running):
        return True
    print("REFUSED  nothing was deleted and the VM is still billing (about Rs 14 an hour; the "
          "6-hour limit and the 02:00 brake still apply). Fix the cause and repeat, or delete "
          "without a copy: make staging-down FLAGS=--no-dump")
    return False


def down(env: dict[str, str], run: tf.Run, base: dict[str, str], ssh: Ssh | None = None,
         dump: bool = True) -> int:
    # Destroy uses none of these, but the provider still validates them: the key must be a real one.
    public = Path(f"{_key(env)}.pub")
    if not public.is_file():
        print(f"FAIL  no public key at {public}")
        return 1
    child = _child(run, base, {"key_vault_name": env.get("KEY_VAULT_NAME", ""),
                               "ssh_from": "192.0.2.1/32",
                               "ssh_public_key": public.read_text(encoding="utf-8").strip()})
    if child is None:
        return 1
    if not dump:
        print("NO DUMP  --no-dump: the database is deleted with the VM and cannot be restored")
    elif not _saved(env, run, base, ssh):
        return 1
    for step in (["init", "-input=false"], ["destroy", "-input=false", "-auto-approve"]):
        code, _ = run(["terraform", CHDIR, *step], child, False)
        if code != 0:
            return code
    print("DOWN. Now run `make azure-sweep`.")
    return 0


def main(argv: list[str] | None = None, run: tf.Run = tf.real_run,
         runner: Runner = azure_cli.real_az, env: dict[str, str] | None = None,
         base_env: dict[str, str] | None = None, ssh: Ssh | None = None) -> int:
    parser = argparse.ArgumentParser(description="The staging VM (SPEC-012).")
    parser.add_argument("command", choices=["up", "prod-up", "down"])
    parser.add_argument("--no-dump", action="store_true",
                        help="down: delete without saving the database first (SPEC-016-R3)")
    args = parser.parse_args(argv)
    values = azure_cli.read_env() if env is None else env
    base = dict(os.environ) if base_env is None else base_env
    if args.command != "down":
        return up(values, run, runner, base, "prod" if args.command == "prod-up" else "staging")
    return down(values, run, base, ssh, dump=not args.no_dump)


if __name__ == "__main__":
    sys.exit(main())
