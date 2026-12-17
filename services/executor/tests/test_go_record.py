"""An approved go or no-go is recorded as one step and calls nothing outside Postgres; the policy
is asked again first, so a freeze after the approval stops a go but not a no-go (SPEC-009-R12)."""
# covers: SPEC-009-R12

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest
from executor_world import ASK, FREEZE, NoCalls, Shop, graph_with
from sqlalchemy import text
from thalam_shared import policy
from thalam_shared.graph import Component, Release, make_graph
from thalam_shared.policy import CheckInput, Verdict
from thalam_shared.proposals import STEP_GO, STEP_JIRA, STEP_SNOW


def _go(shop: Shop, call: str = "go", verdict: str = "go", run_age: str = "5 minutes",
        filed_age: str = "1 minute", decision: str | None = "approve") -> int:
    """A go / no-go proposal citing a fresh-or-not run of the given verdict."""
    shop.as_role(None)
    shop.db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                         " VALUES ('payments-gw', 't', 'service', 'production', '')"
                         " ON CONFLICT DO NOTHING"))
    shop.db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.3.0'"
                         " FROM component WHERE name = 'payments-gw' ON CONFLICT DO NOTHING"))
    run_id = shop.db.execute(text(
        "INSERT INTO check_run (release_id, verdict, source, requested_by, at)"
        " SELECT r.id, :v, 'seeded', 'x', now() - CAST(:ra AS interval) FROM release r"
        " JOIN component c ON c.id = r.component_id"
        " WHERE c.name = 'payments-gw' AND r.version = '3.3.0' RETURNING id"),
        {"v": verdict, "ra": run_age}).scalar_one()
    kind = "release_go" if call == "go" else "release_no_go"
    number = shop.db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, check_run_id, at) VALUES (:k, 'payments-gw', '3.3.0',"
        " :k || '-run-' || CAST(:r AS text), 'roshan', 't1', 'ask', '', 'pending', :r,"
        " now() - CAST(:fa AS interval)) RETURNING id"),
        {"k": kind, "r": run_id, "fa": filed_age}).scalar_one()
    if decision:
        shop.db.execute(text("INSERT INTO decision (proposal_id, verdict, decided_by, reason)"
                             " VALUES (:id, :v, 'priya', '')"), {"id": number, "v": decision})
    return int(number)


def test_an_approved_go_is_recorded_live_with_no_writer_called(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls]) -> None:
    number = _go(shop)
    report = pass_of(writers=silent, mode="live")
    assert shop.steps(number) == [(STEP_GO, "done", "go recorded")]
    assert shop.outcome(number) == "done"
    assert report == [f"proposal {number} (payments-gw 3.3.0): {STEP_GO} done; done"]
    assert STEP_JIRA not in str(shop.steps(number)) and STEP_SNOW not in str(shop.steps(number))


def test_dry_run_records_would_do_and_leaves_it_open(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls]) -> None:
    number = _go(shop)
    assert pass_of(writers=silent, mode="dry-run") == [
        f"proposal {number} (payments-gw 3.3.0): would do {STEP_GO}"]
    assert shop.steps(number) == [(STEP_GO, "would_do", "dry-run")]
    assert shop.outcome(number) is None
    pass_of(writers=silent, mode="dry-run")  # a second pass adds nothing
    assert len(shop.steps(number)) == 1


def test_a_second_live_pass_changes_nothing(shop: Shop, pass_of: Callable[..., list[str]],
                                            silent: dict[str, NoCalls]) -> None:
    number = _go(shop)
    pass_of(writers=silent, mode="live")
    assert pass_of(writers=silent, mode="live") == []  # it has an outcome, so it is not a candidate
    assert len(shop.steps(number)) == 1


def test_a_denied_go_is_closed_denied_and_records_nothing(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls]) -> None:
    number = _go(shop, decision="deny")
    pass_of(writers=silent, mode="live")
    assert shop.outcome(number) == "denied" and shop.steps(number) == []


def test_a_no_go_is_recorded_too(shop: Shop, pass_of: Callable[..., list[str]],
                                 silent: dict[str, NoCalls]) -> None:
    number = _go(shop, call="no-go", verdict="no-go")
    pass_of(writers=silent, mode="live")
    assert shop.outcome(number) == "done" and shop.steps(number)[0][0] == STEP_GO


def test_the_policy_is_asked_with_the_run_the_proposal_cites(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls]) -> None:
    number = _go(shop, run_age="30 minutes", filed_age="1 minute")  # run 29 min old when filed
    asked: list[tuple[tuple[object, ...], object]] = []

    def classify(*args: object, **kwargs: object) -> Verdict:
        asked.append((args, kwargs["check"]))
        return ASK

    pass_of(writers=silent, mode="live", classify=classify)
    assert asked == [((STEP_GO, "ready", False), CheckInput("go", "go", True))]
    assert shop.outcome(number) == "done"


@pytest.fixture
def need_opa() -> None:
    if policy.opa_binary() is None:
        pytest.skip("no opa binary: run `make opa-install`")


def test_a_run_older_than_the_limit_when_filed_is_refused_at_the_door(
        need_opa: None, shop: Shop, pass_of: Callable[..., list[str]],
        silent: dict[str, NoCalls]) -> None:
    number = _go(shop, run_age="200 minutes", filed_age="1 minute")
    report = pass_of(writers=silent, mode="live", classify=policy.classify)
    assert report == [f"proposal {number} (payments-gw 3.3.0): refused by policy before "
                      f"{STEP_GO}: check_stale"]
    assert shop.outcome(number) == "refused" and shop.steps(number) == []


def test_a_go_on_a_failing_run_is_refused_at_the_door(
        need_opa: None, shop: Shop, pass_of: Callable[..., list[str]],
        silent: dict[str, NoCalls]) -> None:
    number = _go(shop, verdict="no-go")
    pass_of(writers=silent, mode="live", classify=policy.classify)
    assert shop.outcome(number) == "refused"


def test_a_freeze_after_approval_refuses_a_go_but_not_a_no_go(
        need_opa: None, shop: Shop, pass_of: Callable[..., list[str]],
        silent: dict[str, NoCalls]) -> None:
    frozen = make_graph([Component("payments-gw", "team-a")], [],
                        [Release("payments-gw", "3.3.0", "ready",
                                 (date(2026, 12, 20), date(2026, 12, 20)))], [FREEZE])
    go = _go(shop)
    no_go = _go(shop, call="no-go", verdict="no-go")
    pass_of(writers=silent, mode="live", graph=frozen, classify=policy.classify)
    assert shop.outcome(go) == "refused" and shop.steps(go) == []
    assert shop.outcome(no_go) == "done"
    assert graph_with().releases  # the helper graph is the unfrozen one
