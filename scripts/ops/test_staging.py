"""`make staging-up` / `staging-down` and `make vault-push`, with no Azure (SPEC-012-R3, R7, R8)."""
# covers: SPEC-012-R3, SPEC-012-R7, SPEC-012-R8

from __future__ import annotations

from pathlib import Path

import pytest
import staging
import vault_push
from az_fakes import FakeAz

SUB = "00000000-0000-0000-0000-000000000000"
DIGEST = "sha256:" + "0" * 64


RELEASE = f"spec:\n  values:\n    image:\n      digest: {DIGEST}\n"


class FakeRun:
    release = RELEASE  # what `git show origin/main:...` prints
    vm = ""            # the running VM's `cluster` tag; empty when there is no VM

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict[str, str]]] = []

    def __call__(self, args: list[str], env: dict[str, str], capture: bool) -> tuple[int, str]:
        self.calls.append((args, env))
        if args[:3] == ["az", "account", "show"]:
            return 0, SUB + "\n"
        if args[:3] == ["az", "vm", "list"]:
            return 0, self.vm
        if args[:2] == ["git", "show"]:
            return 0, self.release
        if args[2:3] == ["output"]:
            return 0, "192.0.2.10"
        return 0, ""

    def terraform(self) -> list[list[str]]:
        return [a for a, _ in self.calls if a[0] == "terraform"]


def _env(tmp_path: Path, **change: str) -> dict[str, str]:
    key = tmp_path / "key"
    Path(f"{key}.pub").write_text("ssh-ed25519 xxxx\n", encoding="utf-8")
    return {"KEY_VAULT_NAME": "xxxx-vault", "STAGING_SSH_FROM": "192.0.2.7/32",
            "STAGING_SSH_KEY": str(key), **change}


def _up(run: FakeRun, env: dict[str, str], runner: FakeAz | None = None) -> int:
    code: int = staging.main(["up"], run=run, runner=runner or FakeAz(), env=env, base_env={})
    return code


@pytest.mark.parametrize("release", ["", "spec: {}\n", RELEASE.replace(DIGEST, "latest")])
def test_up_refuses_without_a_digest_on_main(tmp_path: Path, release: str) -> None:
    # covers: SPEC-015-R1: Flux installs what main says, so main is what is checked
    run = FakeRun()
    run.release = release
    assert _up(run, _env(tmp_path)) == 1
    assert run.terraform() == []


def test_up_reads_the_digest_from_a_freshly_fetched_main(tmp_path: Path) -> None:
    # covers: SPEC-015-R1
    run = FakeRun()
    assert _up(run, _env(tmp_path)) == 0
    calls = [a for a, _ in run.calls]
    fetch = calls.index(["git", "fetch", "--quiet", "origin", "main"])
    show = calls.index(["git", "show", "origin/main:deploy/apps/staging/release.yaml"])
    assert fetch < show
    assert not any(a[0] == "helm" for a in calls)


def test_prod_up_runs_what_was_promoted(tmp_path: Path) -> None:
    # covers: SPEC-015-R9
    run = FakeRun()
    assert staging.main(["prod-up"], run=run, runner=FakeAz(), env=_env(tmp_path),
                        base_env={}) == 0
    calls = [a for a, _ in run.calls]
    assert ["git", "show", "origin/main:deploy/apps/prod/release.yaml"] in calls
    assert next(e for a, e in run.calls if a[2:3] == ["apply"])["TF_VAR_cluster"] == "prod"


def test_prod_up_refuses_while_nothing_is_promoted(tmp_path: Path) -> None:
    # covers: SPEC-015-R9
    run = FakeRun()
    run.release = ""
    assert staging.main(["prod-up"], run=run, runner=FakeAz(), env=_env(tmp_path),
                        base_env={}) == 1
    assert run.terraform() == []


@pytest.mark.parametrize("command,running", [("prod-up", "staging"), ("up", "prod"),
                                             ("prod-up", "None")])
def test_it_does_not_replace_a_vm_of_the_other_environment(tmp_path: Path, command: str,
                                                           running: str) -> None:
    # covers: SPEC-015-R9: one VM is allowed, and replacing it would delete its database
    run = FakeRun()
    run.vm = running
    assert staging.main([command], run=run, runner=FakeAz(), env=_env(tmp_path),
                        base_env={}) == 1
    assert run.terraform() == []


def test_up_checks_and_applies_the_session_root_only(tmp_path: Path) -> None:
    run = FakeRun()
    assert _up(run, _env(tmp_path)) == 0
    steps = run.terraform()
    assert [a[2] for a in steps] == ["init", "apply", "output"]
    assert {a[1] for a in steps} == {"-chdir=infra/envs/azure-staging"}
    env = next(e for a, e in run.calls if a[2:3] == ["apply"])
    assert env["TF_VAR_ssh_from"] == "192.0.2.7/32" and "TF_VAR_manifests" not in env
    assert not any("xxxx-vault" in " ".join(a) or "192.0.2.7" in " ".join(a) for a, _ in run.calls)


def test_up_refuses_while_a_guardrail_is_missing(tmp_path: Path) -> None:
    run, az = FakeRun(), FakeAz()
    az.assignment = None
    assert _up(run, _env(tmp_path), az) == 1
    assert run.terraform() == []


@pytest.mark.parametrize("change", [
    {"STAGING_SSH_FROM": "0.0.0.0/0"}, {"STAGING_SSH_FROM": "192.0.2.0/24"},
    {"STAGING_SSH_FROM": "192.0.2.7"}, {"STAGING_SSH_FROM": ""},
    {"KEY_VAULT_NAME": ""},
], ids=str)
def test_up_refuses_a_wide_open_door_or_a_missing_setting(tmp_path: Path,
                                                          change: dict[str, str]) -> None:
    run = FakeRun()
    assert _up(run, _env(tmp_path, **change)) == 1
    assert run.terraform() == []


def test_up_verifies_who_built_the_image_before_it_creates_anything(tmp_path: Path) -> None:
    # covers: SPEC-014-R6
    run = FakeRun()
    assert _up(run, _env(tmp_path)) == 0
    calls = [a for a, _ in run.calls]
    check = next(a for a in calls if a[0] == "gh")
    assert check[1:4] == ["attestation", "verify", f"oci://ghcr.io/roshanoommenreji/thalam@{DIGEST}"]
    for flag, value in (("--repo", "roshanoommenreji/thalam"),
                        ("--signer-workflow",
                         "roshanoommenreji/thalam/.github/workflows/images.yml"),
                        ("--source-ref", "refs/heads/main")):
        assert check[check.index(flag) + 1] == value
    assert calls.index(check) < calls.index(run.terraform()[0])


@pytest.mark.parametrize("failure", ["refused", "no gh"])
def test_up_refuses_an_image_that_does_not_verify(tmp_path: Path, failure: str) -> None:
    # covers: SPEC-014-R6
    class Unverified(FakeRun):
        def __call__(self, args: list[str], env: dict[str, str],
                     capture: bool) -> tuple[int, str]:
            if args[0] != "gh":
                return super().__call__(args, env, capture)
            if failure == "no gh":
                raise FileNotFoundError("gh")
            return 1, ""

    run = Unverified()
    assert _up(run, _env(tmp_path)) == 1
    assert run.terraform() == []


def test_down_destroys_the_session_root_and_nothing_else(tmp_path: Path) -> None:
    run = FakeRun()
    assert staging.main(["down"], run=run, env=_env(tmp_path), base_env={}) == 0
    steps = run.terraform()
    assert [a[2] for a in steps] == ["init", "destroy"]
    assert {a[1] for a in steps} == {"-chdir=infra/envs/azure-staging"}
    # The provider validates the key even on destroy, so a placeholder stops the teardown.
    env = next(e for a, e in run.calls if a[2:3] == ["destroy"])
    assert env["TF_VAR_ssh_public_key"] == "ssh-ed25519 xxxx"


def test_only_the_listed_settings_are_copied_to_the_vault() -> None:
    names = vault_push.wanted()
    assert "JIRA_READ_TOKEN" in names
    for name in names:
        assert not any(bad in name for bad in ("_WRITE_", "SEED_", "ANTHROPIC",
                                               "SEARCH_", "LANGFUSE", "ALERT")), name
    # covers: SPEC-013-R4: the write settings have their own list and their own command
    assert not set(names) & set(vault_push.write_wanted())
    assert vault_push.write_wanted() == [
        "JIRA_WRITE_EMAIL", "JIRA_WRITE_PROJECT", "JIRA_WRITE_TOKEN",
        "SERVICENOW_WRITE_PASSWORD", "SERVICENOW_WRITE_USER"]


def test_values_reach_az_in_a_file_and_are_never_printed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    seen: list[list[str]] = []

    def runner(args: list[str]) -> tuple[int, str, str]:
        seen.append(args)
        assert Path(args[args.index("--file") + 1]).read_text(encoding="utf-8") == "s3cret-value"
        return 0, "", ""

    env = {name: "s3cret-value" for name in vault_push.wanted()} | {"KEY_VAULT_NAME": "xxxx-v"}
    assert vault_push.main(runner=runner, env=env) == 0
    assert len(seen) == len(vault_push.wanted())
    assert not any("s3cret-value" in " ".join(a) for a in seen)
    assert "s3cret-value" not in capsys.readouterr().out


def test_nothing_is_copied_while_a_value_is_missing() -> None:
    def runner(args: list[str]) -> tuple[int, str, str]:
        raise AssertionError("nothing should be called")

    assert vault_push.main(runner=runner, env={"KEY_VAULT_NAME": "xxxx-v"}) == 1
