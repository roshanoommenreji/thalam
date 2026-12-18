"""The VM turns itself off after the set number of hours (SPEC-012-R5), by a systemd timer.

`shutdown` alone would leave Azure billing the machine; only a deallocate stops the meter. The VM's
identity may do that to this one VM and nothing else.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable

IMDS = "http://169.254.169.254/metadata"
ARM = "https://management.azure.com"

Http = Callable[[str, str, dict[str, str]], bytes]


def http(method: str, url: str, headers: dict[str, str]) -> bytes:
    data = b"" if method == "POST" else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as reply:
        return bytes(reply.read())


def deallocate(send: Http = http) -> None:
    metadata = {"Metadata": "true"}
    token = json.loads(send("GET", f"{IMDS}/identity/oauth2/token?api-version=2018-02-01"
                                   f"&resource={ARM}/", metadata))["access_token"]
    vm = send("GET", f"{IMDS}/instance/compute/resourceId?api-version=2021-02-01&format=text",
              metadata).decode()
    send("POST", f"{ARM}{vm}/deallocate?api-version=2024-07-01",
         {"Authorization": f"Bearer {token}"})


if __name__ == "__main__":
    deallocate()
