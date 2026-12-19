"""Runs once on the staging VM (cloud-init): install k3s, fetch the secrets, then install Flux,
which installs the app from git (SPEC-015).

Standard library only. Secret values go from Key Vault to `kubectl apply` on standard input: they
are never written to disk and never printed. The VM's own identity reads the vault (SPEC-012-R8).
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import tarfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
IMDS = "http://169.254.169.254/metadata"
K3S = Path("/usr/local/bin/k3s")
UNIT = Path("/etc/systemd/system/k3s.service")
FLUX = Path("/usr/local/bin/flux")
KUBECONFIG = "/etc/rancher/k3s/k3s.yaml"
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


def install_flux(url: str, sha256: str, get: Get = http_get, binary: Path = FLUX,
                 run: Run = subprocess.run) -> None:
    """Flux's controllers only (`install`, not `bootstrap`): it gets no git write access
    (SPEC-015-R2). Its own network rules allow all egress, so they are left out and
    `sync_manifests` brings ours."""
    body = get(url, {})
    if hashlib.sha256(body).hexdigest() != sha256:
        raise RuntimeError("flux does not match its pinned SHA-256")
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:gz") as tar:
        member = tar.extractfile("flux")
        assert member is not None
        binary.write_bytes(member.read())
    binary.chmod(0o755)
    run([binary.as_posix(), "install",
         "--components=source-controller,kustomize-controller,helm-controller",
         "--network-policy=false", f"--kubeconfig={KUBECONFIG}"], check=True)


def sync_manifests(repo_url: str, cluster: str) -> str:
    """What Flux watches: `deploy/clusters/<cluster>` on main of the public repository, and the
    rule that keeps Flux's pods away from the VM's identity."""
    meta = {"name": "thalam", "namespace": "flux-system"}
    items = [
        {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
         "metadata": {"name": "no-vm-identity", "namespace": "flux-system"},
         "spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"],
                  "ingress": [{"from": [{"podSelector": {}}]}],
                  "egress": [{"to": [{"namespaceSelector": {}},
                                     {"ipBlock": {"cidr": "0.0.0.0/0",
                                                  "except": ["169.254.169.254/32",
                                                             "168.63.129.16/32"]}}]}]}},
        {"apiVersion": "source.toolkit.fluxcd.io/v1", "kind": "GitRepository", "metadata": meta,
         "spec": {"interval": "1m", "url": repo_url, "ref": {"branch": "main"}}},
        {"apiVersion": "kustomize.toolkit.fluxcd.io/v1", "kind": "Kustomization",
         "metadata": meta,
         "spec": {"interval": "10m", "path": f"./deploy/clusters/{cluster}", "prune": True,
                  "sourceRef": {"kind": "GitRepository", "name": "thalam"}}},
    ]
    return json.dumps({"apiVersion": "v1", "kind": "List", "items": items})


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
    retry("the flux install", lambda: install_flux(config["flux_url"], config["flux_sha256"]))
    sync = sync_manifests(config["repo_url"], config["cluster"])
    retry("the sync", lambda: subprocess.run([*apply, "-"], input=sync, text=True, check=True))


if __name__ == "__main__":
    main()
