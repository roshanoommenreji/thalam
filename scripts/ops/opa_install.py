#!/usr/bin/env python3
"""`make opa-install`: fetch the pinned OPA binary into .tools/ and check its SHA-256 (SPEC-007-R4).

The policy is evaluated by the real `opa` binary (Kaval ADR-0017), so the binary is a supply-chain
input like any other: its version and a SHA-256 for each platform are pinned in scripts/ops/opa.json
(taken from the release's own checksum, cross-checked on the day it was pinned). A download whose
hash differs is deleted and nothing is installed. The folder is git-ignored; CI runs this same
script before the tests, so the laptop and CI evaluate the policy with the same engine.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from collections.abc import Callable
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
PINS = Path(__file__).with_name("opa.json")
TOOLS = ROOT / ".tools"
RELEASES = "https://github.com/open-policy-agent/opa/releases/download"
Fetch = Callable[[str], bytes]


def platform_key(system: str | None = None, machine: str | None = None) -> str:
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    arch = {"amd64": "amd64", "x86_64": "amd64", "arm64": "arm64", "aarch64": "arm64"}.get(machine)
    if arch is None or system not in ("windows", "linux", "darwin"):
        raise SystemExit(f"no pinned OPA for {system}/{machine}: see {PINS.name}")
    return f"{system}-{arch}"


def target(key: str, tools: Path = TOOLS) -> Path:
    return tools / ("opa.exe" if key.startswith("windows") else "opa")


def _download(url: str) -> bytes:
    if not url.startswith(RELEASES + "/"):
        raise ValueError("only OPA's own release URLs are fetched")
    with urlopen(url, timeout=120) as reply:  # noqa: S310 - https, checked above
        return bytes(reply.read())


def install(key: str, fetch: Fetch = _download, tools: Path = TOOLS,
            pins_file: Path = PINS) -> Path:
    pins = json.loads(pins_file.read_text(encoding="utf-8"))
    asset = pins["assets"].get(key)
    if asset is None:
        raise SystemExit(f"no pinned OPA for {key}: see {pins_file.name}")
    dest = target(key, tools)
    if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == asset["sha256"]:
        return dest  # already the pinned binary
    body = fetch(f"{RELEASES}/v{pins['version']}/{asset['name']}")
    if hashlib.sha256(body).hexdigest() != asset["sha256"]:
        dest.unlink(missing_ok=True)  # never leave a binary that failed its check
        raise SystemExit(f"opa {pins['version']} for {key} does not match its pinned SHA-256: "
                         "nothing installed")
    tools.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".part")
    partial.write_bytes(body)
    partial.chmod(0o755)
    partial.replace(dest)
    return dest


def main() -> int:
    key = platform_key()
    path = install(key)
    print(f"opa {json.loads(PINS.read_text(encoding='utf-8'))['version']} ready: "
          f"{path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
