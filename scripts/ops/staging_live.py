"""`make staging-live` and `make staging-dry` (SPEC-013-R3, R4, ADR-0026).

`live` copies the write settings to Key Vault, makes the executor's write secret on the VM and
restarts it live. `dry` undoes all three, and still cleans the vault when the VM is gone. A `live`
that fails part way ends in `dry`. Only names are printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import azure_cli
import staging
import tf
import vault_push
from azure_cli import Runner
from staging_ssh import KUBECTL, Ssh, Vm, connect, real_ssh

TRIES, PAUSE = 12, 5  # a recovered vault entry takes a little while to accept a value

# Runs on the VM as root: the boot script's own reader, so a value goes from the vault to kubectl
# on standard input and nowhere else.
ON_VM = """import json, subprocess, sys
sys.path.insert(0, "/opt/thalam")
import boot
config = json.load(open("/opt/thalam/config.json"))
made = boot.secret_manifests(config["vault"], {wanted})
subprocess.run([boot.K3S.as_posix(), "kubectl", "apply", "-f", "-"], input=made, text=True,
               check=True, capture_output=True)
"""


def _set(runner: Runner, vault: str, key: str, value: str,
         sleep: Callable[[float], None]) -> bool:
    name = key.replace("_", "-")
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "value"
        file.write_text(value, encoding="utf-8")
        for attempt in range(TRIES):
            code, _, stderr = runner(["keyvault", "secret", "set", "--vault-name", vault,
                                      "--name", name, "--file", str(file),
                                      "--encoding", "utf-8", "-o", "none"])
            if code == 0:
                print(f"ok  {key}")
                return True
            if "Deleted" not in stderr and "Conflict" not in stderr:
                break
            if attempt == 0:
                runner(["keyvault", "secret", "recover", "--vault-name", vault,
                        "--name", name, "-o", "none"])
            sleep(PAUSE)
    print(f"FAIL  {key}: {azure_cli.error_code(code, stderr)}")
    return False


def _restart(vm: Vm, mode: str) -> bool:
    for command in (f"{KUBECTL} set env deploy/executor EXECUTOR_MODE={mode}",
                    f"{KUBECTL} rollout restart deploy/executor",
                    f"{KUBECTL} rollout status deploy/executor --timeout=180s"):
        if vm(command)[0] != 0:
            return False
    return True


def live(values: dict[str, str], vm: Vm, runner: Runner, sleep: Callable[[float], None]) -> bool:
    vault = values["KEY_VAULT_NAME"]
    for key in vault_push.write_wanted():
        if not _set(runner, vault, key, values[key], sleep):
            return False
    wanted = json.loads(vault_push.WRITE_NAMES.read_text(encoding="utf-8"))
    if vm("sudo python3 -", ON_VM.format(wanted=json.dumps(wanted)))[0] != 0:
        print("FAIL  the write secret was not made on the VM")
        return False
    if not _restart(vm, "live"):
        print("FAIL  the executor did not restart live")
        return False
    print("LIVE. The executor now writes to the sandboxes. End with `make staging-dry`.")
    return True


def dry(values: dict[str, str], vm: Vm | None, runner: Runner) -> bool:
    ok = False
    if vm is not None:
        removed = vm(f"{KUBECTL} delete secret thalam-executor-write --ignore-not-found")[0] == 0
        ok = _restart(vm, "dry-run") and removed
    print("ok  executor is dry-run, its write secret is gone" if ok else
          "FAIL  could not reach the VM to stop the executor (is it deleted?)")
    for key in vault_push.write_wanted():
        code, _, stderr = runner(["keyvault", "secret", "delete", "--vault-name",
                                  values["KEY_VAULT_NAME"], "--name", key.replace("_", "-"),
                                  "-o", "none"])
        if code != 0 and "NotFound" not in stderr:
            print(f"FAIL  {key}: {azure_cli.error_code(code, stderr)}")
            ok = False
        else:
            print(f"ok  {key} is not in the vault")
    return ok


def main(argv: list[str] | None = None, run: tf.Run = tf.real_run, ssh: Ssh = real_ssh,
         runner: Runner = azure_cli.real_az, env: dict[str, str] | None = None,
         sleep: Callable[[float], None] = time.sleep) -> int:
    parser = argparse.ArgumentParser(description="The executor's live switch (SPEC-013).")
    parser.add_argument("command", choices=["live", "dry"])
    args = parser.parse_args(argv)
    values = azure_cli.read_env() if env is None else env
    if not azure_cli.RESOURCE_NAME.match(values.get("KEY_VAULT_NAME", "")):
        print("FAIL  set KEY_VAULT_NAME in .env")
        return 1
    if args.command == "dry":
        return 0 if dry(values, connect(values, run, ssh), runner) else 1
    missing = [k for k in vault_push.write_wanted() if not values.get(k)]
    if missing:
        print("FAIL  set in .env first: " + ", ".join(missing))
        return 1
    running = staging.vm_cluster(run, dict(os.environ))
    if running not in ("", "staging"):
        print("REFUSED  the executor goes live on staging only; prod stays dry-run (SPEC-015)"
              if running else "REFUSED  could not tell which environment the VM is")
        return 1
    vm = connect(values, run, ssh)
    if vm is None:
        return 1
    done = False
    try:
        done = live(values, vm, runner, sleep)
    finally:  # an error or Ctrl+C must not leave a token behind
        if not done:
            print("Undoing:")
            dry(values, vm, runner)
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
