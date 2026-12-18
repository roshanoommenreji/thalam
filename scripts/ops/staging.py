"""`make staging-up` and `make staging-down`: the session's VM (SPEC-012-R3).

`up` refuses unless every guardrail holds, as `make foundry-up` does, then renders the chart and
applies infra/envs/azure-staging. `down` destroys that root only: the guardrails and the vault are
in another state file and are not touched. Both are safe to repeat. Nothing secret is printed; the
VM's address is shown so you can reach it, and is never written to a file in git.

From .env: KEY_VAULT_NAME, STAGING_SSH_FROM (your address as x.x.x.x/32), STAGING_IMAGE_DIGEST (the
digest the images workflow printed) and STAGING_SSH_KEY (default ~/.ssh/thalam_staging).
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import sys
from pathlib import Path

import azure_cli
import tf
from azure_cli import Runner

CHDIR = "-chdir=infra/envs/azure-staging"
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


def up(env: dict[str, str], run: tf.Run, runner: Runner, base: dict[str, str]) -> int:
    vault = env.get("KEY_VAULT_NAME", "")
    source = env.get("STAGING_SSH_FROM", "")
    digest = env.get("STAGING_IMAGE_DIGEST", "")
    key = _key(env)
    public = Path(f"{key}.pub")
    problems = []
    if not azure_cli.RESOURCE_NAME.match(vault):
        problems.append("KEY_VAULT_NAME")
    if not _one_address(source):
        problems.append("STAGING_SSH_FROM (your address, ending /32)")
    if not DIGEST.match(digest):
        problems.append("STAGING_IMAGE_DIGEST (sha256:...)")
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
    code, chart = run(["helm", "template", "thalam", "deploy/chart", "--set",
                       f"image.digest={digest}"], base, True)
    if code != 0 or not chart.strip():
        print("FAIL  the chart did not render")
        return 1
    child = _child(run, base, {"key_vault_name": vault, "ssh_from": source,
                               "ssh_public_key": public.read_text(encoding="utf-8").strip(),
                               "manifests": chart})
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


def down(env: dict[str, str], run: tf.Run, base: dict[str, str]) -> int:
    # Destroy uses none of these, but the provider still validates them: the key must be a real one.
    public = Path(f"{_key(env)}.pub")
    if not public.is_file():
        print(f"FAIL  no public key at {public}")
        return 1
    child = _child(run, base, {"key_vault_name": env.get("KEY_VAULT_NAME", ""),
                               "ssh_from": "192.0.2.1/32",
                               "ssh_public_key": public.read_text(encoding="utf-8").strip(),
                               "manifests": ""})
    if child is None:
        return 1
    for step in (["init", "-input=false"], ["destroy", "-input=false", "-auto-approve"]):
        code, _ = run(["terraform", CHDIR, *step], child, False)
        if code != 0:
            return code
    print("DOWN. Now run `make azure-sweep`.")
    return 0


def main(argv: list[str] | None = None, run: tf.Run = tf.real_run,
         runner: Runner = azure_cli.real_az, env: dict[str, str] | None = None,
         base_env: dict[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The staging VM (SPEC-012).")
    parser.add_argument("command", choices=["up", "down"])
    args = parser.parse_args(argv)
    values = azure_cli.read_env() if env is None else env
    base = dict(os.environ) if base_env is None else base_env
    if args.command == "up":
        return up(values, run, runner, base)
    return down(values, run, base)


if __name__ == "__main__":
    sys.exit(main())
