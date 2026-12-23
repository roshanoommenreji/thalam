"""Queries from fixed templates and a validated name only (SPEC-011-R3); a bad read is a gap,
never a number (SPEC-011-R5)."""
# covers: SPEC-011-R3
# covers: SPEC-011-R5

from __future__ import annotations

import json
from datetime import UTC, datetime
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

import pytest
from thalam_watcher.signals import PrometheusClient

END = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def _vector(value: str) -> bytes:
    return json.dumps({"status": "success", "data": {
        "resultType": "vector", "result": [{"metric": {}, "value": [1, value]}]}}).encode()


class Fake:
    def __init__(self, reply: bytes | Exception) -> None:
        self.reply = reply
        self.urls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_it_asks_five_fixed_questions_about_one_component() -> None:
    fake = Fake(_vector("0.5"))
    got = PrometheusClient("http://127.0.0.1:9090", fake).period("payments-gw", END, 120)
    assert (got.errors, got.latency, got.traffic, got.saturation) == (0.5, 0.5, 0.5, 0.5)
    assert got.expected == 24 and got.samples == 0  # 0.5 of a sample is not a sample
    asked = [parse_qs(urlsplit(u).query) for u in fake.urls]
    assert all(q["time"] == [str(END.timestamp())] for q in asked)
    assert [q["query"][0] for q in asked] == [
        'sum(increase(http_errors_total{component="payments-gw"}[120s]))'
        ' / sum(increase(http_requests_total{component="payments-gw"}[120s]))',
        'avg_over_time(request_latency_p95_seconds{component="payments-gw"}[120s])',
        'sum(rate(http_requests_total{component="payments-gw"}[120s]))',
        'avg_over_time(saturation_ratio{component="payments-gw"}[120s])',
        'count_over_time(saturation_ratio{component="payments-gw"}[120s])']


@pytest.mark.parametrize("reply", [
    URLError("down"), OSError("reset"), b"not json", b'{"status": "error"}',
    b'{"status": "success", "data": {"result": []}}', _vector("NaN"), _vector("+Inf"),
    _vector("-1"), _vector("soon")])
def test_anything_but_a_finite_number_is_a_gap(reply: bytes | Exception) -> None:
    got = PrometheusClient("http://localhost:9090", Fake(reply)).period("web-shop", END, 60)
    assert (got.errors, got.latency, got.traffic, got.saturation, got.samples) == (
        None, None, None, None, 0)


@pytest.mark.parametrize("name", ['x"} or up{a="', "Payments", "", "a" * 41])
def test_a_name_that_is_not_a_component_is_refused_before_any_request(name: str) -> None:
    fake = Fake(_vector("1"))
    with pytest.raises(ValueError):
        PrometheusClient("http://127.0.0.1:9090", fake).period(name, END, 60)
    assert fake.urls == []


@pytest.mark.parametrize("address", ["http://example.com:9090", "https://127.0.0.1:9090",
                                     "http://127.0.0.1.evil.test", "file:///etc/passwd",
                                     "https://prometheus:9090", "http://prometheus.evil.test",
                                     "http://prometheus.evil.test:9090", "http://xprometheus:9090",
                                     "http://user@prometheus.evil.test:9090"])
def test_only_a_local_prometheus_is_read(address: str) -> None:
    with pytest.raises(ValueError):
        PrometheusClient(address)


def test_the_cluster_service_name_is_read_and_nothing_else_beside_loopback() -> None:
    # covers: SPEC-013-R9
    # The VM's watch job runs in a pod and reaches Prometheus by the Service the chart creates.
    # That one name is allowed beside loopback; any other host stays refused.
    fake = Fake(_vector("0.02"))
    PrometheusClient("http://prometheus:9090", fake).period("payments-gw", END, 120)
    base = "http://prometheus:9090/api/v1/query?"
    assert fake.urls and all(u.startswith(base) for u in fake.urls)
