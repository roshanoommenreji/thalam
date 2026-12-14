"""`make opa-install` checks what it downloads (SPEC-007-R4)."""
# covers: SPEC-007-R4

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import opa_install
import pytest


def _pins(tmp_path: Path, body: bytes, key: str = "linux-amd64") -> Path:
    path = tmp_path / "opa.json"
    path.write_text(json.dumps({"version": "9.9.9", "assets": {key: {
        "name": "opa_fake", "sha256": hashlib.sha256(body).hexdigest()}}}), encoding="utf-8")
    return path


def test_the_real_pins_name_every_platform_with_a_sha256() -> None:
    pins = json.loads(opa_install.PINS.read_text(encoding="utf-8"))
    assert pins["version"].count(".") == 2
    for key in ("windows-amd64", "linux-amd64", "linux-arm64"):
        assert len(pins["assets"][key]["sha256"]) == 64, key


def test_a_matching_download_is_installed(tmp_path: Path) -> None:
    body = b"pretend opa"
    seen: list[str] = []

    def fetch(url: str) -> bytes:
        seen.append(url)
        return body

    path = opa_install.install("linux-amd64", fetch, tmp_path / "tools", _pins(tmp_path, body))
    assert path.read_bytes() == body and path.name == "opa"
    assert seen == [f"{opa_install.RELEASES}/v9.9.9/opa_fake"]


def test_a_wrong_hash_installs_nothing_and_removes_what_was_there(tmp_path: Path) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "opa").write_bytes(b"an older file")
    pins = _pins(tmp_path, b"the real one")
    with pytest.raises(SystemExit, match="does not match"):
        opa_install.install("linux-amd64", lambda _url: b"tampered", tools, pins)
    assert not (tools / "opa").exists()
    assert not list(tools.glob("*.part"))


def test_an_already_pinned_binary_is_not_fetched_again(tmp_path: Path) -> None:
    body = b"pretend opa"
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "opa").write_bytes(body)

    def never(_url: str) -> bytes:
        raise AssertionError("fetched again")

    assert opa_install.install("linux-amd64", never, tools, _pins(tmp_path, body)).exists()


def test_the_windows_binary_is_an_exe_and_an_unknown_platform_is_refused(tmp_path: Path) -> None:
    assert opa_install.target("windows-amd64", tmp_path).name == "opa.exe"
    assert opa_install.platform_key("Windows", "AMD64") == "windows-amd64"
    assert opa_install.platform_key("Linux", "aarch64") == "linux-arm64"
    with pytest.raises(SystemExit):
        opa_install.platform_key("Plan9", "mips")


def test_only_opas_own_release_urls_are_fetched() -> None:
    with pytest.raises(ValueError):
        opa_install._download("https://example.com/opa")
