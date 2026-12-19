"""The fake service the post-release watch measures (SPEC-011-R1)."""
# covers: SPEC-011-R1

from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import fake_service
import pytest

NAMES = ("http_requests_total", "http_errors_total", "request_latency_p95_seconds",
         "saturation_ratio")


def _values(body: str, component: str) -> dict[str, float]:
    found = re.findall(rf'^(\w+)\{{component="{component}"\}} ([0-9.]+)$', body, re.MULTILINE)
    return {name: float(value) for name, value in found}


def test_every_component_has_the_four_metrics() -> None:
    service = fake_service.Service()
    body = service.render()
    for component in fake_service.COMPONENTS:
        assert set(_values(body, component)) == set(NAMES)


def test_counters_only_grow_and_degrading_changes_the_signals() -> None:
    service = fake_service.Service()
    service.advance(60)
    healthy = _values(service.render(), "payments-gw")
    service.degrade("payments-gw")
    service.advance(60)
    bad = _values(service.render(), "payments-gw")
    requests = bad["http_requests_total"] - healthy["http_requests_total"]
    errors = bad["http_errors_total"] - healthy["http_errors_total"]
    assert requests > 0 and errors / requests == pytest.approx(0.12)
    assert healthy["http_errors_total"] / healthy["http_requests_total"] == pytest.approx(0.01)
    assert bad["request_latency_p95_seconds"] == pytest.approx(
        2.5 * healthy["request_latency_p95_seconds"])
    assert bad["saturation_ratio"] == 0.95 > healthy["saturation_ratio"]
    # another component is untouched, and recovering puts the first one back
    assert _values(service.render(), "promo-svc")["saturation_ratio"] == (
        healthy["saturation_ratio"])
    service.recover()
    assert _values(service.render(), "payments-gw")["saturation_ratio"] == (
        healthy["saturation_ratio"])


@pytest.fixture
def address() -> Iterator[str]:
    server = fake_service.serve(fake_service.Service(), port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def test_it_serves_metrics_and_takes_degrade_and_recover(address: str) -> None:
    assert address.startswith("http://127.0.0.1:")  # loopback, never every interface
    urlopen(Request(f"{address}/degrade?component=promo-svc", method="POST"), timeout=5)
    body = urlopen(f"{address}/metrics", timeout=5).read().decode()
    assert _values(body, "promo-svc")["saturation_ratio"] == 0.95
    assert _values(body, "payments-gw")["saturation_ratio"] < 0.9
    urlopen(Request(f"{address}/recover", method="POST"), timeout=5)
    body = urlopen(f"{address}/metrics", timeout=5).read().decode()
    assert _values(body, "promo-svc")["saturation_ratio"] < 0.9


def test_it_listens_on_every_interface_only_when_asked() -> None:
    # covers: SPEC-013-R9
    for host, expected in ((None, "127.0.0.1"), ("0.0.0.0", "0.0.0.0")):
        server = (fake_service.serve(fake_service.Service(), port=0) if host is None
                  else fake_service.serve(fake_service.Service(), port=0, host=host))
        try:
            assert server.server_address[0] == expected
        finally:
            server.server_close()


@pytest.mark.parametrize(("method", "path", "status"), [
    ("GET", "/", 404), ("POST", "/metrics", 404), ("GET", "/degrade", 404),
    ("POST", "/degrade?component=nope", 400)])
def test_anything_else_is_refused(address: str, method: str, path: str, status: int) -> None:
    with pytest.raises(HTTPError) as caught:
        urlopen(Request(address + path, method=method), timeout=5)
    assert caught.value.code == status
