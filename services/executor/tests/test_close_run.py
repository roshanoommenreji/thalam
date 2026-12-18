"""An approved close: policy before every step, each step once, and the release's state after
(SPEC-011-R10, R11)."""
# covers: SPEC-011-R10
# covers: SPEC-011-R11

from __future__ import annotations

from collections.abc import Callable

import pytest
from executor_world import Calls, NoCalls, Shop, graph_with
from sqlalchemy import text
from thalam_shared import policy
from thalam_shared.graph import Graph
from thalam_shared.proposals import STEP_CLOSE, STEP_RELEASE, STEP_ROLLBACK

VERIFYING = graph_with("verifying")


def _close(shop: Shop, verdict: str = "healthy", kind: str = "release_close",
           run_age: str = "5 minutes") -> int:
    shop.as_role(None)
    shop.db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                         " VALUES ('payments-gw', 't', 'service', 'production', '')"))
    shop.db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.3.0'"
                         " FROM component"))
    deployment = shop.db.execute(text(
        "INSERT INTO deployment (release_id, deployed_by) SELECT id, 'x' FROM release"
        " RETURNING id")).scalar_one()
    run_id = shop.db.execute(text(
        "INSERT INTO watch_run (deployment_id, verdict, window_minutes, at)"
        " VALUES (:d, :v, 15, now() - CAST(:a AS interval)) RETURNING id"),
        {"d": deployment, "v": verdict, "a": run_age}).scalar_one()
    number = shop.db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, watch_run_id, at) VALUES (:k, 'payments-gw', '3.3.0',"
        " :k || '-' || CAST(:r AS text), 'roshan', 'watch', 'ask', '', 'pending', :r, now())"
        " RETURNING id"), {"k": kind, "r": run_id}).scalar_one()
    shop.db.execute(text("INSERT INTO decision (proposal_id, verdict, decided_by, reason)"
                         " VALUES (:id, 'approve', 'priya', '')"), {"id": number})
    return int(number)


def _released(shop: Shop) -> list[tuple[str, str]]:
    shop.as_role(None)
    return [(r[0], r[1]) for r in shop.db.execute(text(
        "SELECT state, source FROM release_event ORDER BY at"))]


def _writers() -> dict[str, Calls]:
    return {STEP_RELEASE: Calls(STEP_RELEASE), STEP_CLOSE: Calls(STEP_CLOSE)}


def _live(pass_of: Callable[..., list[str]], writers: object, graph: Graph = VERIFYING,
          mode: str = "live") -> list[str]:
    return pass_of(writers=writers, mode=mode, graph=graph, classify=policy.classify)


def test_a_healthy_close_closes_the_change_then_releases_and_marks_it_released(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = _close(shop)
    _live(pass_of, _writers())
    assert [s for s, _, _ in shop.steps(number)] == [STEP_CLOSE, STEP_RELEASE]
    assert shop.outcome(number) == "done"
    assert _released(shop) == [("released", "runtime")]


def test_a_degraded_close_records_the_recommendation_and_leaves_the_state(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = _close(shop, "degraded", "release_close_issues")
    writers = _writers()
    _live(pass_of, writers)
    assert shop.steps(number) == [(STEP_ROLLBACK, "done", "rollback recommended"),
                                  (STEP_CLOSE, "done", "made")]
    assert writers[STEP_RELEASE].asked == 0 and shop.outcome(number) == "done"
    assert _released(shop) == []


def test_a_change_not_yet_advanced_releases_nothing_and_is_retried(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = _close(shop)
    writers = _writers()
    writers[STEP_CLOSE].fail = "rejected"
    _live(pass_of, writers)
    assert writers[STEP_RELEASE].asked == 0 and shop.outcome(number) is None
    writers[STEP_CLOSE].fail = None
    shop.backdate_executions()
    _live(pass_of, writers)
    assert shop.outcome(number) == "done"
    assert [w.asked for w in writers.values()] == [1, 2]


def test_a_crash_between_the_steps_repeats_neither(shop: Shop,
                                                   pass_of: Callable[..., list[str]]) -> None:
    number = _close(shop)
    writers = _writers()
    writers[STEP_RELEASE].fail = "unreachable"
    _live(pass_of, writers)
    writers[STEP_RELEASE].fail = None
    shop.backdate_executions()
    _live(pass_of, writers)
    assert writers[STEP_CLOSE].asked == 1 and shop.outcome(number) == "done"


@pytest.mark.parametrize(("verdict", "run_age", "graph"), [
    ("degraded", "5 minutes", VERIFYING),              # the cited run does not say healthy
    ("healthy", "61 minutes", VERIFYING),              # stale when it was filed
    ("healthy", "5 minutes", graph_with("released"))])  # moved on since
def test_the_policy_stops_it_before_anything_is_called(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls],
        verdict: str, run_age: str, graph: Graph) -> None:
    number = _close(shop, verdict, run_age=run_age)
    report = _live(pass_of, {STEP_RELEASE: NoCalls(), STEP_CLOSE: NoCalls()}, graph)
    assert "refused by policy" in report[0]
    assert shop.outcome(number) == "refused" and _released(shop) == []


def test_dry_run_records_would_do_and_changes_nothing(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls]) -> None:
    number = _close(shop)
    silent_close = {STEP_RELEASE: NoCalls(), STEP_CLOSE: NoCalls()}
    _live(pass_of, silent_close, mode="dry-run")
    _live(pass_of, silent_close, mode="dry-run")
    assert [(s, r) for s, r, _ in shop.steps(number)] == [
        (STEP_CLOSE, "would_do"), (STEP_RELEASE, "would_do")]
    assert shop.outcome(number) is None and _released(shop) == []
