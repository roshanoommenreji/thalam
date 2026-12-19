"""Reaching the running staging VM over SSH, shared by the session commands (SPEC-013).

The address comes from the staging root's state and is never written to git. Remote commands are
fixed strings; anything a person typed is checked against its pattern before it goes near one.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable

import azure_cli
import staging
import tf

# (argv, stdin, capture) -> (exit code, stdout when captured)
Ssh = Callable[[list[str], str | None, bool], tuple[int, str]]
KUBECTL = "sudo k3s kubectl"


def real_ssh(args: list[str], stdin: str | None, capture: bool) -> tuple[int, str]:
    exe = shutil.which(args[0]) or args[0]
    done = subprocess.run([exe, *args[1:]], input=stdin, capture_output=capture, text=True,
                          encoding="utf-8", errors="replace", check=False)
    return done.returncode, done.stdout if capture else ""


class Vm:
    def __init__(self, env: dict[str, str], address: str, ssh: Ssh) -> None:
        self._base = ["ssh", "-i", str(staging._key(env)), "-o", "BatchMode=yes",
                      "-o", "ConnectTimeout=30", "-o", "ServerAliveInterval=30",
                      "-o", "StrictHostKeyChecking=accept-new", f"thalam@{address}"]
        self._ssh = ssh

    def __call__(self, command: str, stdin: str | None = None,
                 capture: bool = True) -> tuple[int, str]:
        return self._ssh([*self._base, command], stdin, capture)


def connect(env: dict[str, str], run: tf.Run, ssh: Ssh) -> Vm | None:
    code, address = run(["terraform", staging.CHDIR, "output", "-raw", "public_ip"],
                        dict(os.environ), True)
    if code != 0 or not address.strip():
        print(f"FAIL  no VM address: is it up? (`make staging-up`, in {azure_cli.ROOT.name})")
        return None
    return Vm(env, address.strip(), ssh)
