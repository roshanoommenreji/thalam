"""Runs once on the staging VM (cloud-init): install k3s, fetch the secrets, apply the chart.

Standard library only. Secret values go from Key Vault to `kubectl apply` on standard input: they
are never written to disk and never printed. The VM's own identity reads the vault (SPEC-012-R8).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
IMDS = "http://169.254.169.254/metadata"
K3S = Path("/usr/local/bin/k3s")
UNIT = Path("/etc/systemd/system/k3s.service")
TRIES, PAUSE = 30, 10  # a new role assignment can take a few minutes to reach the vault

Get = Callable[[str, dict[str, str]], bytes]
Run = Callable[..., Any]


def http_get(url: str, headers: dict[str, str]) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=300) as reply:
        return bytes(reply.read())


def retry(what: str, action: Callable[[], Any], sleep: Callable[[float], None] = time.sleep) -> Any:
    for attempt in range(1, TRIES + 1):
        try:
            return action()
        except Exception as err:  # the reason is printed by class only: a URL names the vault
            if attempt == TRIES:
                raise RuntimeError(f"{what}: gave up after {TRIES} tries") from None
            print(f"waiting for {what} ({type(err).__name__})")
            sleep(PAUSE)
    raise AssertionError("unreachable")


def install_k3s(url: str, sha256: str, get: Get = http_get, binary: Path = K3S,
                unit: Path = UNIT, run: Run = subprocess.run) -> None:
    body = get(url, {})
    if hashlib.sha256(body).hexdigest() != sha256:
        raise RuntimeError("k3s does not match its pinned SHA-256")
    binary.write_bytes(body)
    binary.chmod(0o755)
    unit.write_text(
        "[Unit]\nAfter=network-online.target\nWants=network-online.target\n"
        "[Service]\nType=notify\nRestart=always\nDelegate=yes\nKillMode=process\n"
        f"ExecStart={binary.as_posix()} server --disable=traefik --disable=servicelb "
        "--write-kubeconfig-mode=600\n"
        "[Install]\nWantedBy=multi-user.target\n", encoding="utf-8")
    run(["systemctl", "daemon-reload"], check=True)
    run(["systemctl", "enable", "--now", "k3s"], check=True)


def secret_manifests(vault: str, wanted: dict[str, list[str]], get: Get = http_get,
                     sleep: Callable[[float], None] = time.sleep) -> str:
    """One Kubernetes Secret per pod, as a JSON list for `kubectl apply -f -`."""
    token_url = (f"{IMDS}/identity/oauth2/token?api-version=2018-02-01"
                 "&resource=https://vault.azure.net")
    token = retry("the VM's identity",
                  lambda: json.loads(get(token_url, {"Metadata": "true"}))["access_token"], sleep)
    auth = {"Authorization": f"Bearer {token}"}
    values: dict[str, str] = {}
    # The log gives a position in the sorted list from secrets.json, not the setting's name.
    for n, key in enumerate(sorted({k for keys in wanted.values() for k in keys}), start=1):
        url = f"https://{vault}.vault.azure.net/secrets/{key.replace('_', '-')}?api-version=7.4"
        values[key] = retry(f"vault entry {n}",
                            lambda url=url: json.loads(get(url, auth))["value"], sleep)
    items = [{"apiVersion": "v1", "kind": "Secret", "metadata": {"name": name},
              "stringData": {k: values[k] for k in keys}} for name, keys in wanted.items()]
    return json.dumps({"apiVersion": "v1", "kind": "List", "items": items})


def main() -> None:
    config = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    retry("the k3s download", lambda: install_k3s(config["k3s_url"], config["k3s_sha256"]))
    manifests = secret_manifests(config["vault"], config["secrets"])
    apply = [K3S.as_posix(), "kubectl", "apply", "-f"]
    retry("the cluster", lambda: subprocess.run([*apply, "-"], input=manifests, text=True,
                                                check=True, capture_output=True))
    retry("the chart", lambda: subprocess.run([*apply, str(HERE / "chart.yaml")], check=True))


if __name__ == "__main__":
    main()
