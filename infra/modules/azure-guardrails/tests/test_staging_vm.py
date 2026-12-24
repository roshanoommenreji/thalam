"""The session's VM: one way in, a small identity, secrets on no disk (SPEC-012-R5, R7, R8)."""
# covers: SPEC-012-R5, SPEC-012-R7, SPEC-012-R8

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import tarfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

STAGING = Path(__file__).resolve().parents[2] / "staging-vm"
TF = (STAGING / "main.tf").read_text(encoding="utf-8")
CLOUD_INIT = (STAGING / "cloud-init.yaml").read_text(encoding="utf-8")
SECRETS: dict[str, list[str]] = json.loads((STAGING / "secrets.json").read_text(encoding="utf-8"))


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, STAGING / "files" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


boot, deallocate = _load("boot"), _load("deallocate")


def test_the_only_inbound_rule_is_ssh_from_one_address() -> None:
    assert TF.count("security_rule {") == 1
    assert re.search(r'destination_port_range\s*=\s*"22"', TF)
    assert re.search(r"source_address_prefix\s*=\s*var\.ssh_from", TF)
    assert re.search(r"disable_password_authentication\s*=\s*true", TF)


def test_the_vm_takes_its_name_size_and_disk_from_the_numbers() -> None:
    for line in (r"name\s*=\s*local\.h\.vm_name", r"size\s*=\s*local\.h\.vm_size",
                 r"disk_size_gb\s*=\s*local\.h\.os_disk_gb"):
        assert re.search(line, TF), line


def test_the_vms_identity_gets_two_narrow_roles_and_no_more() -> None:
    roles = re.findall(r'role_definition_name\s*=\s*"([^"]+)"', TF)
    assert roles == ["Key Vault Secrets User", "Thalam self deallocate"]


def test_the_timer_is_armed_before_the_boot_script_runs() -> None:
    run = CLOUD_INIT.split("runcmd:")[1]
    assert run.index("thalam-deallocate.timer") < run.index("boot.py")
    assert "OnBootSec=${max_hours}h" in CLOUD_INIT


def test_it_deallocates_itself_and_does_not_only_shut_down() -> None:
    calls: list[tuple[str, str]] = []

    def send(method: str, url: str, headers: dict[str, str]) -> bytes:
        calls.append((method, url))
        if "identity/oauth2" in url:
            return b'{"access_token": "xxxx"}'
        return b"/subscriptions/0/resourceGroups/rg-thalam/providers/x/virtualMachines/vm"

    deallocate.deallocate(send)
    method, url = calls[-1]
    assert method == "POST" and "/virtualMachines/vm/deallocate?" in url


def test_k3s_with_the_wrong_checksum_is_not_installed(tmp_path: Path) -> None:
    ran: list[Any] = []
    with pytest.raises(RuntimeError):
        boot.install_k3s("u", "0" * 64, get=lambda u, h: b"other", binary=tmp_path / "k3s",
                         unit=tmp_path / "unit", run=lambda *a, **k: ran.append(a))
    assert ran == [] and not (tmp_path / "k3s").exists()


def test_k3s_with_the_pinned_checksum_is_installed_without_extras(tmp_path: Path) -> None:
    body = b"k3s"
    boot.install_k3s("u", hashlib.sha256(body).hexdigest(), get=lambda u, h: body,
                     binary=tmp_path / "k3s", unit=tmp_path / "unit", run=lambda *a, **k: None)
    unit = (tmp_path / "unit").read_text(encoding="utf-8")
    assert "--disable=traefik" in unit and "--disable=servicelb" in unit


def _tarball(name: str, body: bytes) -> bytes:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        info = tarfile.TarInfo(name)
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    return packed.getvalue()


def test_flux_with_the_wrong_checksum_is_not_installed(tmp_path: Path) -> None:
    # covers: SPEC-015-R1
    ran: list[Any] = []
    with pytest.raises(RuntimeError):
        boot.install_flux("u", "0" * 64, get=lambda u, h: _tarball("flux", b"x"),
                          binary=tmp_path / "flux", run=lambda *a, **k: ran.append(a))
    assert ran == [] and not (tmp_path / "flux").exists()


def test_flux_is_installed_small_and_without_its_allow_all_network_rules(tmp_path: Path) -> None:
    # covers: SPEC-015-R1, SPEC-015-R2: `install`, never `bootstrap`, so no git write access
    ran: list[list[str]] = []
    packed = _tarball("flux", b"the-binary")
    boot.install_flux("u", hashlib.sha256(packed).hexdigest(), get=lambda u, h: packed,
                      binary=tmp_path / "flux", run=lambda args, **k: ran.append(args))
    assert (tmp_path / "flux").read_bytes() == b"the-binary"
    (args,) = ran
    assert args[1] == "install"
    assert "--components=source-controller,kustomize-controller,helm-controller" in args
    assert "--network-policy=false" in args


def test_flux_reads_the_public_repository_and_cannot_reach_the_vms_identity() -> None:
    # covers: SPEC-015-R2, SPEC-012-R9
    made = json.loads(boot.sync_manifests("https://example.invalid/repo", "staging"))["items"]
    by_kind = {item["kind"]: item for item in made}
    source = by_kind["GitRepository"]["spec"]
    assert source["url"] == "https://example.invalid/repo" and source["ref"] == {"branch": "main"}
    assert "secretRef" not in source
    assert by_kind["Kustomization"]["spec"]["path"] == "./deploy/clusters/staging"
    policy = by_kind["NetworkPolicy"]
    assert policy["metadata"]["namespace"] == "flux-system"
    assert policy["spec"]["podSelector"] == {}
    blocked = policy["spec"]["egress"][0]["to"][1]["ipBlock"]["except"]
    assert blocked == ["169.254.169.254/32", "168.63.129.16/32"]
    assert policy["spec"]["ingress"] == [{"from": [{"podSelector": {}}]}]


def test_the_boot_data_carries_no_rendered_chart() -> None:
    # covers: SPEC-015-R1
    assert "manifests" not in TF and "chart.yaml" not in CLOUD_INIT
    assert re.search(r'repo_url\s*=\s*"https://github\.com/roshanoommenreji/thalam"', TF)


def test_each_process_holds_only_what_it_reads() -> None:
    # covers: SPEC-013-R2, SPEC-013-R4
    jira = {"JIRA_SANDBOX_CLOUD_ID", "JIRA_SANDBOX_EMAIL", "JIRA_READ_TOKEN"}
    expected = {
        "thalam-approver": {"POSTGRES_DB", "THALAM_APPROVER_PASSWORD", "SLACK_BOT_TOKEN",
                            "SLACK_APP_TOKEN", "SLACK_CHANNEL_ID", "SLACK_APPROVERS"},
        "thalam-executor": {"POSTGRES_DB", "THALAM_EXECUTOR_PASSWORD", "SERVICENOW_BASE_URL",
                            "JIRA_SANDBOX_CLOUD_ID"},
        "thalam-checker": {"POSTGRES_DB", "THALAM_CHECKER_PASSWORD", "SERVICENOW_BASE_URL",
                           "SERVICENOW_READ_USER", "SERVICENOW_READ_PASSWORD", *jira},
        "thalam-noter": {"POSTGRES_DB", "THALAM_NOTER_PASSWORD", *jira},
        "thalam-watcher": {"POSTGRES_DB", "THALAM_WATCHER_PASSWORD"},
        "thalam-purger": {"POSTGRES_DB", "THALAM_PURGER_PASSWORD"},
        "thalam-deploy": {"POSTGRES_DB", "THALAM_LOADER_PASSWORD"},
    }
    assert {name: set(SECRETS[name]) for name in expected} == expected
    assert set(SECRETS) == {*expected, "thalam-postgres", "thalam-seed", "thalam-gateway"}
    write = json.loads((STAGING / "write-secrets.json").read_text(encoding="utf-8"))
    assert list(write) == ["thalam-executor-write"]
    for name, keys in SECRETS.items():
        assert not set(keys) & set(write["thalam-executor-write"]), name
        assert any(k.startswith("SLACK_") for k in keys) == (name == "thalam-approver"), name
    # Only the write command and the live switch ever read the write list.
    assert "write-secrets" not in (STAGING / "main.tf").read_text(encoding="utf-8")
    assert "write-secrets" not in (STAGING / "files" / "boot.py").read_text(encoding="utf-8")


def test_each_pod_gets_a_secret_of_only_its_own_names() -> None:
    def get(url: str, headers: dict[str, str]) -> bytes:
        if "identity/oauth2" in url:
            return b'{"access_token": "xxxx"}'
        name = url.split("/secrets/")[1].split("?")[0]
        assert "_" not in name  # Key Vault names take hyphens only
        return json.dumps({"value": f"value-of-{name}"}).encode()

    made = json.loads(boot.secret_manifests("xxxx", SECRETS, get, sleep=lambda _: None))
    data = {i["metadata"]["name"]: i["stringData"] for i in made["items"]}
    assert {name: sorted(d) for name, d in data.items()} == {
        name: sorted(keys) for name, keys in SECRETS.items()}
    assert data["thalam-gateway"]["JIRA_READ_TOKEN"] == "value-of-JIRA-READ-TOKEN"
    assert "THALAM_EXECUTOR_PASSWORD" not in data["thalam-gateway"]


def test_a_vault_that_never_answers_stops_the_boot_without_naming_it() -> None:
    def get(url: str, headers: dict[str, str]) -> bytes:
        raise OSError(url)

    with pytest.raises(RuntimeError) as caught:
        boot.secret_manifests("name-of-vault", SECRETS, get, sleep=lambda _: None)
    assert "name-of-vault" not in str(caught.value) and caught.value.__cause__ is None
