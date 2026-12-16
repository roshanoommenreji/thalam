"""The executor asks the policy again, before every step, with the graph as it is then
(SPEC-007-R5): a release that entered a freeze after its approval is refused at the door."""
# covers: SPEC-007-R5

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest
from executor_world import ASK, Calls, NoCalls, Shop, graph_with
from thalam_shared import policy
from thalam_shared.policy import Verdict
from thalam_shared.proposals import STEP_JIRA, STEP_SNOW


def test_the_policy_is_asked_before_every_step_with_todays_graph(
        shop: Shop, pass_of: Callable[..., list[str]], writers: dict[str, Calls]) -> None:
    shop.file(decision="approve")
    asked: list[tuple[str, str, bool]] = []

    def classify(step: str, state: str, in_freeze: bool, **_: object) -> Verdict:
        asked.append((step, state, in_freeze))
        return ASK

    pass_of(writers=writers, mode="live", classify=classify,
            graph=graph_with("change_approved"))
    assert asked == [(STEP_JIRA, "change_approved", False), (STEP_SNOW, "change_approved", False)]


def test_a_release_that_entered_a_freeze_after_approval_is_refused_and_nothing_goes_out(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls]) -> None:
    number = shop.file(decision="approve")
    inside = graph_with("ready", (date(2026, 12, 22), date(2026, 12, 22)))  # in the year-end freeze
    report = pass_of(writers=silent, mode="live", graph=inside,
                     classify=lambda s, st, f, **k: Verdict(klass="never", reason="freeze")
                     if f else ASK)
    assert shop.outcome(number) == "refused"
    assert report == [f"proposal {number} (payments-gw 3.3.0): refused by policy before "
                      "jira.create_version: freeze"]
    assert shop.steps(number) == []


def test_a_policy_that_turns_never_halfway_leaves_the_first_step_and_says_partial(
        shop: Shop, pass_of: Callable[..., list[str]], writers: dict[str, Calls]) -> None:
    number = shop.file(decision="approve")
    answers = iter([ASK, Verdict(klass="never", reason="freeze")])
    pass_of(writers=writers, mode="live", classify=lambda *a, **k: next(answers))
    assert shop.outcome(number) == "partial"
    assert [r for _s, r, _d in shop.steps(number)] == ["done"]  # step 1 stays recorded
    assert writers[STEP_SNOW].asked == 0


def test_a_release_that_vanished_from_the_graph_is_refused(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls]) -> None:
    number = shop.file("9.9.9", decision="approve")  # the graph only has 3.3.0

    pass_of(writers=silent, mode="live",
            classify=lambda step, state, frozen, **k: Verdict(klass="never", reason="unknown")
            if state == "unknown" else ASK)
    assert shop.outcome(number) == "refused"


def test_the_real_policy_and_the_real_graph_refuse_a_freeze(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls]) -> None:
    """No fake: the one policy.rego through `opa`, as the agent used when it filed."""
    if policy.opa_binary() is None:
        pytest.skip("no opa binary: run `make opa-install`")
    number = shop.file(decision="approve")
    inside = graph_with("ready", (date(2026, 12, 22), date(2026, 12, 22)))
    pass_of(writers=silent, mode="live", graph=inside, classify=policy.classify)
    assert shop.outcome(number) == "refused"


def test_the_executor_and_the_agent_share_one_classify() -> None:
    import inspect

    from thalam_agent import lookups
    from thalam_executor import run
    assert inspect.signature(run.run_once).parameters["classify"].default is policy.classify
    assert inspect.signature(lookups.run).parameters["classify"].default is policy.classify
