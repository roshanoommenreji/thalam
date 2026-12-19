"""A stand-in for the released services, so the post-release watch has something to measure
(SPEC-011-R1). `python scripts/dev/fake_service.py` serves Prometheus metrics on 127.0.0.1:9100.

POST /degrade[?component=x] makes one component (or all) unhealthy; POST /recover undoes it. It
serves no real traffic: the counters grow with the clock, at a steady rate, so a verdict in a demo
depends only on whether somebody degraded it. It listens on the loopback address unless --host says
otherwise (the staging VM's pod does, inside the cluster only).
"""

from __future__ import annotations

import argparse
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

COMPONENTS = ("cart-api", "catalog-svc", "checkout-svc", "ledger-svc", "payments-gw",
              "pricing-svc", "promo-svc", "web-shop")
PORT = 9100
REQUESTS_PER_SECOND = 50.0
# (error ratio, p95 latency in seconds, saturation)
HEALTHY = (0.01, 0.2, 0.4)
DEGRADED = (0.12, 0.5, 0.95)


class Service:
    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._seen = clock() if clock else 0.0
        self._requests = dict.fromkeys(COMPONENTS, 0.0)
        self._errors = dict.fromkeys(COMPONENTS, 0.0)
        self._bad: set[str] = set()

    def advance(self, seconds: float) -> None:
        """Count the requests of `seconds` of traffic, at each component's current error rate."""
        with self._lock:
            self._add(seconds)

    def _add(self, seconds: float) -> None:
        for name in COMPONENTS:
            made = REQUESTS_PER_SECOND * seconds
            self._requests[name] += made
            self._errors[name] += made * (DEGRADED if name in self._bad else HEALTHY)[0]

    def _catch_up(self) -> None:
        if self._clock is not None:
            now = self._clock()
            self._add(now - self._seen)
            self._seen = now

    def degrade(self, component: str | None = None) -> None:
        with self._lock:
            self._catch_up()  # the traffic so far keeps the health it had
            self._bad |= set(COMPONENTS if component is None else (component,))

    def recover(self) -> None:
        with self._lock:
            self._catch_up()
            self._bad.clear()

    def render(self) -> str:
        with self._lock:
            self._catch_up()
            lines = []
            for name in COMPONENTS:
                _, latency, saturation = DEGRADED if name in self._bad else HEALTHY
                label = f'{{component="{name}"}}'
                lines += [f"http_requests_total{label} {self._requests[name]:.3f}",
                          f"http_errors_total{label} {self._errors[name]:.3f}",
                          f"request_latency_p95_seconds{label} {latency}",
                          f"saturation_ratio{label} {saturation}"]
            return "\n".join(lines) + "\n"


def serve(service: Service, port: int = PORT, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status: int, body: str = "") -> None:
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            if self.path == "/metrics":
                self._reply(200, service.render())
            else:
                self._reply(404)

        def do_POST(self) -> None:
            parts = urlsplit(self.path)
            component = parse_qs(parts.query).get("component", [None])[0]
            if parts.path == "/recover":
                service.recover()
                self._reply(200, "recovered\n")
            elif parts.path != "/degrade":
                self._reply(404)
            elif component is not None and component not in COMPONENTS:
                self._reply(400, "unknown component\n")
            else:
                service.degrade(component)
                self._reply(200, "degraded\n")

        def log_message(self, format: str, *args: object) -> None:
            return  # a scrape every 5 s would drown the terminal

    return ThreadingHTTPServer((host, port), Handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fake_service")
    parser.add_argument("--port", type=int, default=PORT)
    # Only the chart passes another address: in a pod, loopback would hide it from Prometheus.
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args(argv)
    server = serve(Service(time.monotonic), args.port, args.host)
    print(f"fake service on http://127.0.0.1:{args.port}/metrics (Ctrl+C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
