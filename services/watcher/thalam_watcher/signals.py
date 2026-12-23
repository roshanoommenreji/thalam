"""Read the four golden signals from a local Prometheus (SPEC-011-R3, R5).

Every query is a template in this file with one hole, the component name, which must match the
same strict pattern the database holds. Only instant queries, only GET, only a loopback address
or the one in-cluster Service name.
What comes back is read as a finite, non-negative number or not at all: no label, message or other
text from the metrics system is kept or shown (CLAUDE.md rule 4).
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

from thalam_shared.proposals import COMPONENT

from thalam_watcher.verdict import Period

SCRAPE_SECONDS = 5  # deploy/prometheus.yml
TIMEOUT_SECONDS = 10
# Loopback, and the name of the Service the chart gives Prometheus. The VM's watch job is a pod and
# reaches it by that name (SPEC-013-R9). Nothing else: not a suffix, not another port-forward host.
LOCAL = ("127.0.0.1", "localhost", "prometheus")

QUERIES = {
    "errors": 'sum(increase(http_errors_total{{component="{c}"}}[{w}s]))'
              ' / sum(increase(http_requests_total{{component="{c}"}}[{w}s]))',
    "latency": 'avg_over_time(request_latency_p95_seconds{{component="{c}"}}[{w}s])',
    "traffic": 'sum(rate(http_requests_total{{component="{c}"}}[{w}s]))',
    "saturation": 'avg_over_time(saturation_ratio{{component="{c}"}}[{w}s])',
    "samples": 'count_over_time(saturation_ratio{{component="{c}"}}[{w}s])',
}

Get = Callable[[str], bytes]


def _get(url: str) -> bytes:
    with urlopen(url, timeout=TIMEOUT_SECONDS) as reply:  # noqa: S310 - http to loopback only
        return bytes(reply.read(65536))


class PrometheusClient:
    def __init__(self, base_url: str, get: Get = _get) -> None:
        parts = urlsplit(base_url)
        if parts.scheme != "http" or parts.hostname not in LOCAL:
            raise ValueError("PROMETHEUS_URL must be an http address on 127.0.0.1, localhost"
                             " or prometheus")
        self._base = f"http://{parts.hostname}:{parts.port or 9090}/api/v1/query"
        self._get = get

    def _number(self, query: str, at: datetime) -> float | None:
        url = f"{self._base}?{urlencode({'query': query, 'time': at.timestamp()})}"
        try:
            reply = json.loads(self._get(url))
            if reply["status"] != "success":
                return None
            value = float(reply["data"]["result"][0]["value"][1])
        except (OSError, ValueError, LookupError, TypeError):
            return None
        return value if math.isfinite(value) and value >= 0 else None

    def period(self, component: str, end: datetime, seconds: int) -> Period:
        """The `seconds` ending at `end`."""
        if not COMPONENT.fullmatch(component):
            raise ValueError("a component is 1 to 40 of a-z, 0-9 and -")
        got = {name: self._number(query.format(c=component, w=seconds), end)
               for name, query in QUERIES.items()}
        return Period(got["errors"], got["latency"], got["traffic"], got["saturation"],
                      samples=int(got["samples"] or 0), expected=seconds // SCRAPE_SECONDS)
