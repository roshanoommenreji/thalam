"""`make staging-run`, `staging-degrade`, `staging-recover` (SPEC-013-R8, R9).

A job is one Kubernetes Job on the VM, with the image the VM is already running and only that
process's secret. Its log is printed as it runs and its exit code is this command's.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
import time

import azure_cli
import tf
import yaml
from staging_ssh import KUBECTL, Ssh, Vm, connect, real_ssh
from thalam_shared.proposals import COMPONENT, VERSION

# job -> (module, secret)
JOBS = {"check": ("thalam_checker", "thalam-checker"), "notes": ("thalam_noter", "thalam-noter"),
        "deploy": ("thalam_watcher.deploy", "thalam-deploy"),
        "watch": ("thalam_watcher", "thalam-watcher"),
        "retention": ("thalam_shared.retention", "thalam-purger")}  # SPEC-019: the purge
NO_RELEASE = ("retention",)  # jobs that are about no component and version

# Wait for the pod to start, follow its log, then take its exit code.
FOLLOW = """N={name}
for i in $(seq 1 150); do
  p=$({kubectl} get pod -l job-name=$N -o jsonpath='{{.items[0].status.phase}}' 2>/dev/null)
  case "$p" in Running|Succeeded|Failed) break;; esac
  sleep 2
done
{kubectl} logs -f job/$N
for i in $(seq 1 30); do
  c=$({kubectl} get pod -l job-name=$N \
    -o jsonpath='{{.items[0].status.containerStatuses[0].state.terminated.exitCode}}')
  [ -n "$c" ] && exit "$c"
  sleep 1
done
exit 70"""


def _environment(what: str, window: str) -> list[dict[str, str]]:
    values = {"POSTGRES_HOST": "postgres", "POSTGRES_PORT": "5432", "USER": "staging-run"}
    if what == "notes":
        chart = azure_cli.ROOT / "deploy" / "chart" / "values.yaml"
        values["LLM_LOCAL_BASE_URL"] = "http://ollama:11434"
        values["LLM_LOCAL_MODEL"] = yaml.safe_load(chart.read_text(encoding="utf-8"))["model"]
    if what == "watch":
        values["PROMETHEUS_URL"] = "http://prometheus:9090"
        if window:
            values["WATCH_WINDOW_MINUTES"] = window
    return [{"name": k, "value": v} for k, v in values.items()]


def manifest(name: str, what: str, image: str, component: str, version: str,
             window: str) -> str:
    module, secret = JOBS[what]
    container = {"name": what, "image": image,
                 "command": (["python", "-m", module, "--apply"] if what in NO_RELEASE
                             else ["python", "-m", module, component, version]),
                 "envFrom": [{"secretRef": {"name": secret}}],
                 "env": _environment(what, window),
                 "resources": {"limits": {"memory": "512Mi"}}}
    pod = {"restartPolicy": "Never", "automountServiceAccountToken": False,
           "securityContext": {"runAsNonRoot": True, "runAsUser": 10001},
           "containers": [container]}
    return json.dumps({"apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": name},
                       "spec": {"backoffLimit": 0, "ttlSecondsAfterFinished": 3600,
                                "template": {"spec": pod}}})


def _job(vm: Vm, what: str, component: str, version: str, window: str) -> int:
    code, image = vm(f"{KUBECTL} get deploy gateway "
                     "-o jsonpath='{.spec.template.spec.containers[0].image}'")
    if code != 0 or "@sha256:" not in image:
        print("FAIL  could not read the VM's image")
        return 1
    name = f"run-{what}-{int(time.time())}"
    code, _ = vm(f"{KUBECTL} apply -f -",
                 manifest(name, what, image.strip(), component, version, window))
    if code != 0:
        print("FAIL  the job was not created")
        return 1
    code, _ = vm(FOLLOW.format(name=name, kubectl=KUBECTL), capture=False)
    return code


def _switch(vm: Vm, path: str) -> int:
    program = ("import urllib.request as u; "
               f"print(u.urlopen(u.Request('http://127.0.0.1:9100{path}', method='POST'), "
               "timeout=10).read().decode().strip())")
    code, _ = vm(f"{KUBECTL} exec deploy/fake-service -- python -c {shlex.quote(program)}",
                 capture=False)
    return code


def main(argv: list[str] | None = None, run: tf.Run = tf.real_run, ssh: Ssh = real_ssh,
         env: dict[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Work the running staging VM (SPEC-013).")
    parser.add_argument("what", choices=[*JOBS, "degrade", "recover"])
    parser.add_argument("component", nargs="?", default="")
    parser.add_argument("version", nargs="?", default="")
    parser.add_argument("--window", default="", help="watch window in minutes")
    args = parser.parse_args(argv)
    needs_release = args.what in JOBS and args.what not in NO_RELEASE
    good = (not args.window or args.window.isdigit()) and (
        bool(COMPONENT.fullmatch(args.component)) and bool(VERSION.fullmatch(args.version))
        if needs_release else
        not args.component or bool(COMPONENT.fullmatch(args.component)))
    if not good:
        print("a component is a-z, 0-9 and -; a version is three numbers joined by dots",
              file=sys.stderr)
        return 2
    vm = connect(azure_cli.read_env() if env is None else env, run, ssh)
    if vm is None:
        return 1
    if args.what == "recover":
        return _switch(vm, "/recover")
    if args.what == "degrade":
        return _switch(vm, "/degrade" + (f"?component={args.component}" if args.component else ""))
    return _job(vm, args.what, args.component, args.version, args.window)


if __name__ == "__main__":
    sys.exit(main())
