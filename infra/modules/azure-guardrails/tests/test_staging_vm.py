"""The session's VM: one way in, a small identity, secrets on no disk (SPEC-012-R5, R7, R8)."""
# covers: SPEC-012-R5, SPEC-012-R7, SPEC-012-R8

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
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
