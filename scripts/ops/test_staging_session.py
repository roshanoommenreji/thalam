"""The commands that work the running VM, with no VM: jobs, records, live and back (SPEC-013)."""
# covers: SPEC-013-R3, SPEC-013-R4, SPEC-013-R7, SPEC-013-R8, SPEC-013-R9, SPEC-013-R10

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import staging_live
import staging_records
import staging_run
import vault_push
from thalam_watcher.signals import PrometheusClient

SUB = "00000000-0000-0000-0000-000000000000"
IMAGE = "ghcr.io/x/thalam@sha256:" + "0" * 64
DUMP = "-- PostgreSQL database dump\nCOPY x;\n-- PostgreSQL database dump complete\n"


def terraform(args: list[str], env: dict[str, str], capture: bool) -> tuple[int, str]:
    if args[:3] == ["az", "vm", "list"]:
        return 0, "staging\n"
    return 0, "192.0.2.10\n"


class FakeSsh:
    """Records every remote command; `fail` makes the ones containing that text exit 1."""

    def __init__(self, fail: str = "", out: str = "") -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail, self.out = fail, out

    def __call__(self, args: list[str], stdin: str | None, capture: bool) -> tuple[int, str]:
        command = args[-1]
        self.calls.append((command, stdin or ""))
        if self.fail and self.fail in command:
            return 1, ""
        if "get deploy gateway" in command:
            return 0, IMAGE
        return 0, self.out

    def commands(self) -> list[str]:
        return [c for c, _ in self.calls]


class FakeVault:
    def __init__(self, names: list[str] | None = None, deleted: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.names = set(names or [])
        self.deleted = {"x"} if deleted else set()

    def __call__(self, args: list[str]) -> tuple[int, str, str]:
        self.calls.append(args)
        verb = args[2]
        name = args[args.index("--name") + 1]
        if verb == "set" and self.deleted:
            return 1, "", "(Conflict) ObjectIsDeletedButRecoverable"
        if verb == "recover":
            self.deleted.clear()
        if verb == "set":
            self.names.add(name)
        if verb == "delete":
            if name not in self.names:
                return 3, "", "(SecretNotFound) no such secret"
            self.names.discard(name)
        return 0, "", ""


def env(tmp_path: Path) -> dict[str, str]:
    values = {name: "s3cret-value" for name in vault_push.write_wanted()}
    return {**values, "KEY_VAULT_NAME": "xxxx-vault", "STAGING_SSH_KEY": str(tmp_path / "key")}


def job(ssh: FakeSsh) -> dict[str, Any]:
    (manifest,) = [stdin for command, stdin in ssh.calls if "apply" in command]
    loaded: dict[str, Any] = json.loads(manifest)
    return loaded


@pytest.mark.parametrize(("what", "secret"), [
    ("check", "thalam-checker"), ("notes", "thalam-noter"),
    ("deploy", "thalam-deploy"), ("watch", "thalam-watcher")])
def test_each_job_gets_only_its_own_secret(tmp_path: Path, what: str, secret: str) -> None:
    ssh = FakeSsh()
    assert staging_run.main([what, "payments-gw", "3.2.1"], run=terraform, ssh=ssh,
                            env=env(tmp_path)) == 0
    spec = job(ssh)["spec"]["template"]["spec"]
    (container,) = spec["containers"]
    assert container["envFrom"] == [{"secretRef": {"name": secret}}]
    assert container["image"] == IMAGE  # what the VM is running, not what the laptop thinks
    assert container["command"][-2:] == ["payments-gw", "3.2.1"]
    assert spec["automountServiceAccountToken"] is False and spec["restartPolicy"] == "Never"
    assert spec["securityContext"] == {"runAsNonRoot": True, "runAsUser": 10001}


@pytest.mark.parametrize("bad", [["payments-gw;rm", "3.2.1"], ["payments-gw", "$(id)"],
                                 ["", ""]])
def test_a_bad_component_or_version_never_reaches_the_vm(tmp_path: Path, bad: list[str]) -> None:
    ssh = FakeSsh()
    assert staging_run.main(["check", *bad], run=terraform, ssh=ssh, env=env(tmp_path)) == 2
    assert ssh.calls == []


def test_a_jobs_own_exit_code_comes_back(tmp_path: Path) -> None:
    ssh = FakeSsh(fail="logs -f")
    assert staging_run.main(["check", "payments-gw", "3.3.0"], run=terraform, ssh=ssh,
                            env=env(tmp_path)) == 1


def test_degrade_and_recover_call_the_fake_service_inside_the_cluster(tmp_path: Path) -> None:
    ssh = FakeSsh()
    assert staging_run.main(["degrade", "payments-gw"], run=terraform, ssh=ssh,
                            env=env(tmp_path)) == 0
    assert staging_run.main(["recover"], run=terraform, ssh=ssh, env=env(tmp_path)) == 0
    first, second = ssh.commands()
    assert "deploy/fake-service" in first and "/degrade?component=payments-gw" in first
    assert "/recover" in second
    assert staging_run.main(["degrade", "a'b"], run=terraform, ssh=FakeSsh(),
                            env=env(tmp_path)) == 2


def test_the_records_are_copied_outside_the_repository(tmp_path: Path) -> None:
    ssh = FakeSsh(out=DUMP)
    values = {**env(tmp_path), "STAGING_RECORDS_DIR": str(tmp_path / "records")}
    assert staging_records.main(run=terraform, ssh=ssh, env=values) == 0
    (file,) = (tmp_path / "records").iterdir()
    assert file.read_text(encoding="utf-8") == DUMP
    (command,) = ssh.commands()
    for table in ("proposal", "decision", "execution", "outcome", "audit_event"):
        assert f"-t {table}" in command


def test_records_are_refused_inside_the_repository(tmp_path: Path) -> None:
    ssh = FakeSsh(out=DUMP)
    values = {**env(tmp_path), "STAGING_RECORDS_DIR": str(staging_records.ROOT / "records")}
    assert staging_records.main(run=terraform, ssh=ssh, env=values) == 1
    assert ssh.calls == []


@pytest.mark.parametrize("ssh", [FakeSsh(fail="pg_dump"), FakeSsh(out=""),
                                 FakeSsh(out="-- PostgreSQL database dump\nCOPY x;\n")])
def test_a_failed_or_cut_off_dump_is_a_failure(tmp_path: Path, ssh: FakeSsh) -> None:
    values = {**env(tmp_path), "STAGING_RECORDS_DIR": str(tmp_path / "records")}
    assert staging_records.main(run=terraform, ssh=ssh, env=values) == 1
    assert not (tmp_path / "records").exists()


def test_live_copies_the_write_settings_and_prints_names_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    ssh, vault = FakeSsh(), FakeVault()
    assert staging_live.main(["live"], run=terraform, ssh=ssh, runner=vault,
                             env=env(tmp_path)) == 0
    assert len(vault.names) == 5
    assert any("EXECUTOR_MODE=live" in c for c in ssh.commands())
    (script,) = [stdin for _, stdin in ssh.calls if stdin]
    assert "thalam-executor-write" in script and "s3cret-value" not in script
    assert "s3cret-value" not in capsys.readouterr().out
    assert not any("s3cret-value" in " ".join(a) for a in vault.calls)


def test_an_entry_deleted_last_session_is_recovered(tmp_path: Path) -> None:
    vault = FakeVault(deleted=True)
    assert staging_live.main(["live"], run=terraform, ssh=FakeSsh(), runner=vault,
                             env=env(tmp_path), sleep=lambda _: None) == 0
    assert any(a[2] == "recover" for a in vault.calls)


@pytest.mark.parametrize("fail", ["python3", "EXECUTOR_MODE=live", "rollout status"])
def test_a_half_done_live_switch_ends_in_dry_run(tmp_path: Path, fail: str) -> None:
    ssh, vault = FakeSsh(fail=fail), FakeVault()
    assert staging_live.main(["live"], run=terraform, ssh=ssh, runner=vault,
                             env=env(tmp_path)) == 1
    assert vault.names == set()
    assert any("EXECUTOR_MODE=dry-run" in c for c in ssh.commands())
    assert any("delete secret thalam-executor-write" in c for c in ssh.commands())


def test_dry_cleans_the_vault_even_when_the_vm_is_gone(tmp_path: Path) -> None:
    ssh = FakeSsh(fail="kubectl")
    vault = FakeVault([n.replace("_", "-") for n in vault_push.write_wanted()])
    assert staging_live.main(["dry"], run=terraform, ssh=ssh, runner=vault, env=env(tmp_path)) == 1
    assert vault.names == set()


def test_dry_is_safe_to_repeat(tmp_path: Path) -> None:
    assert staging_live.main(["dry"], run=terraform, ssh=FakeSsh(), runner=FakeVault(),
                             env=env(tmp_path)) == 0


def test_the_executor_is_never_switched_live_on_prod(tmp_path: Path) -> None:
    # covers: SPEC-015-R9
    def on_prod(args: list[str], env: dict[str, str], capture: bool) -> tuple[int, str]:
        return (0, "prod\n") if args[:3] == ["az", "vm", "list"] else terraform(args, env, capture)

    ssh, vault = FakeSsh(), FakeVault()
    assert staging_live.main(["live"], run=on_prod, ssh=ssh, runner=vault, env=env(tmp_path)) == 1
    assert ssh.calls == [] and vault.calls == []


def test_live_needs_every_write_setting(tmp_path: Path) -> None:
    ssh, vault = FakeSsh(), FakeVault()
    values = env(tmp_path) | {"JIRA_WRITE_TOKEN": ""}
    assert staging_live.main(["live"], run=terraform, ssh=ssh, runner=vault, env=values) == 1
    assert ssh.calls == [] and vault.calls == []


def test_the_address_the_vm_watch_job_sets_is_one_the_watcher_reads() -> None:
    # Found live 2026-12-23: the job set http://prometheus:9090 and the watcher refused it, and
    # nothing tied the two together. Now the job's own value is handed to the watcher's own check.
    values = {e["name"]: e["value"] for e in staging_run._environment("watch", "2")}
    PrometheusClient(values["PROMETHEUS_URL"])
