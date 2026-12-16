"""The fixture company and its scenarios (SPEC-002-R13): the files, then the graph. No database."""
# covers: SPEC-002-R13

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from thalam_collector.company import read_company, to_graph
from thalam_shared.graph import (
    Step,
    downstream,
    must_ship_before,
    prod_version,
    release,
    release_order,
    upstream,
)

COMPANY = Path(__file__).resolve().parents[3] / "evals" / "company"
FIXTURE = read_company(COMPANY)
GRAPH = to_graph(FIXTURE)


def _labels(steps: Iterable[Step]) -> list[str]:
    return [s.release.label for s in steps]


def test_eight_components_across_four_teams_and_no_warning() -> None:
    assert len(FIXTURE.catalog.components) == 8
    assert FIXTURE.catalog.groups == {"storefront", "checkout", "pricing", "finance"}
    assert {c.owner for c in FIXTURE.catalog.components} == FIXTURE.catalog.groups
    assert FIXTURE.warnings == ()
    assert (len(FIXTURE.releases), sum(len(r.events) for r in FIXTURE.releases),
            len(FIXTURE.items), len(FIXTURE.windows)) == (19, 87, 14, 2)
    assert sum(len(c.depends_on) for c in FIXTURE.catalog.components) == 11
    assert sum(len(r.needs) for r in FIXTURE.releases) == 9
    # every release has its Jira version, except the two SPEC-007 leaves for a proposal to create
    without = {(r.component, r.version) for r in FIXTURE.releases if not r.jira_version_id}
    assert without == {("payments-gw", "3.3.0"), ("payments-gw", "3.4.0")}


def test_the_dependency_web() -> None:
    assert upstream(GRAPH, "cart-api") == ["catalog-svc", "ledger-svc", "pricing-svc", "promo-svc"]
    assert downstream(GRAPH, "ledger-svc") == [
        "cart-api", "checkout-svc", "payments-gw", "pricing-svc", "web-shop"]


def test_the_gate() -> None:
    answer = must_ship_before(GRAPH, "cart-api", "2.3")
    assert _labels(answer.steps) == ["pricing-svc 1.8.0"]
    assert ("ledger-svc", "4.2.0") in [(s.need.component, s.prod) for s in answer.satisfied]
    assert answer.blockers == ()
    # ledger-svc 4.3.0 is in flight, yet it is not a step: prod's 4.2.0 already meets the need.
    assert release(GRAPH, "ledger-svc", "4.3.0").in_flight
    assert prod_version(GRAPH, "ledger-svc") == "4.2.0"
    assert "ledger-svc 4.3.0" not in _labels(answer.steps)


def test_a_two_step_chain() -> None:
    answer = must_ship_before(GRAPH, "checkout-svc", "3.0.0")
    assert _labels(answer.steps) == ["payments-gw 3.2.1", "pricing-svc 1.8.0", "cart-api 2.3.0"]
    # payments-gw 3.2.0 would satisfy the need but was rolled back, so 3.2.1 is the step.
    assert answer.blockers == ()


def test_a_blocker() -> None:
    answer = must_ship_before(GRAPH, "web-shop", "5.1.0")
    assert [(b.need.component, b.reason) for b in answer.blockers] == [
        ("catalog-svc", "no release satisfies >=3.0.0 (prod runs 2.5.0)")]
    assert _labels(answer.steps) == ["pricing-svc 1.8.0", "cart-api 2.3.0"]


def test_a_cancelled_and_a_rolled_back_release() -> None:
    states = {r.label: r.state for r in GRAPH.releases}
    assert states["promo-svc 1.3.0"] == "cancelled"
    assert states["payments-gw 3.2.0"] == "rolled_back"
    assert prod_version(GRAPH, "payments-gw") == "3.1.0"
    assert prod_version(GRAPH, "promo-svc") == "1.2.0"
    # Neither is in the order. payments-gw has three in flight now (SPEC-007 added 3.3.0 and
    # 3.4.0), and the lower-version-first rule keeps them in version order.
    assert [r.label for r in release_order(GRAPH)] == [
        "ledger-svc 4.3.0", "payments-gw 3.2.1", "pricing-svc 1.8.0", "cart-api 2.3.0",
        "payments-gw 3.3.0", "checkout-svc 3.0.0", "payments-gw 3.4.0", "web-shop 5.1.0"]


def test_a_slipped_release_shows_its_new_window() -> None:
    assert release(GRAPH, "pricing-svc", "1.8.0").window == (date(2026, 12, 3), date(2026, 12, 3))
    slipped = next(r for r in FIXTURE.releases
                   if (r.component, r.version) == ("pricing-svc", "1.8.0"))
    assert [e.kind for e in slipped.events][-1] == "replan"
    assert slipped.events[0].window == (date(2026, 12, 1), date(2026, 12, 1))


def test_a_december_freeze() -> None:
    assert any(w.kind == "freeze" and w.starts.month == 12 for w in GRAPH.windows)
    assert {w.kind for w in GRAPH.windows} == {"freeze", "blackout"}


def test_every_host_is_xxxx() -> None:
    files = [p for p in sorted(COMPANY.rglob("*")) if p.is_file()]
    assert files  # a folder that is missing or empty proves nothing
    for path in files:
        for host in re.findall(r"https?://([^/\s\"']+)", path.read_text(encoding="utf-8")):
            assert host == "xxxx.atlassian.net", (path.name, host)
