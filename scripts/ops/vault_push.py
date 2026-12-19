"""`make vault-push`: copy the VM's settings from .env to Key Vault (SPEC-012-R8).

Only the names in infra/modules/staging-vm/secrets.json are copied, and none of them can write
anywhere outside the database. A value goes to `az` in a temporary file, never on a command line,
and is never printed.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import azure_cli
from azure_cli import Runner

VM = azure_cli.ROOT / "infra" / "modules" / "staging-vm"
NAMES = VM / "secrets.json"
WRITE_NAMES = VM / "write-secrets.json"  # only `make staging-live` copies these (SPEC-013-R4)


def _keys(file: Path) -> list[str]:
    groups: dict[str, list[str]] = json.loads(file.read_text(encoding="utf-8"))
    return sorted({key for keys in groups.values() for key in keys})


def wanted() -> list[str]:
    return _keys(NAMES)


def write_wanted() -> list[str]:
    return _keys(WRITE_NAMES)


def main(runner: Runner = azure_cli.real_az, env: dict[str, str] | None = None) -> int:
    values = azure_cli.read_env() if env is None else env
    vault = values.get("KEY_VAULT_NAME", "")
    if not azure_cli.RESOURCE_NAME.match(vault):
        print("FAIL  set KEY_VAULT_NAME in .env")
        return 1
    missing = [k for k in wanted() if not values.get(k)]
    if missing:
        print("FAIL  set in .env first: " + ", ".join(missing))
        return 1
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "value"
        for key in wanted():
            file.write_text(values[key], encoding="utf-8")
            code, _, stderr = runner(["keyvault", "secret", "set", "--vault-name", vault,
                                      "--name", key.replace("_", "-"), "--file", str(file),
                                      "--encoding", "utf-8", "-o", "none"])
            if code != 0:
                print(f"FAIL  {key}: {azure_cli.error_code(code, stderr)}")
                return 1
            print(f"ok  {key}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
