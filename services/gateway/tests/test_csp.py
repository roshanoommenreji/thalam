# covers: SPEC-005-R12
from __future__ import annotations

import re
from pathlib import Path

import pytest
from gateway_world import ORIGIN, World
from thalam_gateway.app import CSP

DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


def test_every_response_carries_the_policy_and_the_headers(world: World) -> None:
    client, csrf = world.sign_in()
    streamed = client.post("/api/ask", json={"question": "hi"},
                           headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
    replies = [world.client.get("/api/me"),  # 401
               client.post("/api/ask", json={"question": "hi"}),  # 403: no csrf
               world.client.get("/"), world.client.get("/healthz"), streamed]
    assert [r.status_code for r in replies][:2] == [401, 403]
    for reply in replies:
        assert reply.headers["content-security-policy"] == CSP
        assert reply.headers["x-content-type-options"] == "nosniff"
        assert reply.headers["referrer-policy"] == "no-referrer"
        assert reply.headers["x-frame-options"] == "DENY"
    assert streamed.headers["cache-control"] == "no-store"


def test_the_script_policy_allows_no_inline_or_eval() -> None:
    script = next(part for part in CSP.split(";") if part.strip().startswith("script-src"))
    assert "unsafe-inline" not in script and "unsafe-eval" not in script
    assert CSP.startswith("default-src 'self'")


def test_the_front_page_is_served_with_an_external_script_only(world: World) -> None:
    page = world.client.get("/")
    assert page.status_code == 200 and '<script src="/assets/x.js">' in page.text
    assert re.search(r"<script(?![^>]*\bsrc=)", page.text) is None


def test_the_built_page_has_no_inline_script() -> None:
    index = DIST / "index.html"
    if not index.exists():
        pytest.skip("web/dist is not built yet (`make web-build`); the CI web job builds it first")
    assert re.search(r"<script(?![^>]*\bsrc=)", index.read_text(encoding="utf-8")) is None
