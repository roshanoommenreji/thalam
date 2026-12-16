"""Running twice changes nothing; a half-finished proposal finishes only what is missing
(SPEC-007-R9)."""
# covers: SPEC-007-R9

from __future__ import annotations

from collections.abc import Callable

from executor_world import Calls, Shop
from thalam_shared.proposals import STEP_JIRA, STEP_SNOW


def test_a_second_pass_changes_nothing(shop: Shop, pass_of: Callable[..., list[str]],
                                       writers: dict[str, Calls]) -> None:
    number = shop.file(decision="approve")
    pass_of(writers=writers, mode="live")
    assert pass_of(writers=writers, mode="live") == []  # the outcome row closed it
    assert [w.asked for w in writers.values()] == [1, 1]
    assert shop.outcome(number) == "done"


def test_a_step_whose_thing_already_exists_is_already_done_not_created_twice(
        shop: Shop, pass_of: Callable[..., list[str]], writers: dict[str, Calls]) -> None:
    number = shop.file(decision="approve")
    writers[STEP_JIRA].made.add("release_records:payments-gw@3.3.0")  # made by someone else
    pass_of(writers=writers, mode="live")
    assert [r for _s, r, _d in shop.steps(number)] == ["already_done", "done"]
    assert shop.outcome(number) == "done"


def test_a_failure_in_step_two_keeps_step_one_and_a_rerun_finishes_step_two_only(
        shop: Shop, pass_of: Callable[..., list[str]], writers: dict[str, Calls]) -> None:
    number = shop.file(decision="approve")
    writers[STEP_SNOW].fail = "unreachable"
    first = pass_of(writers=writers, mode="live")
    assert first == [f"proposal {number} (payments-gw 3.3.0): servicenow.create_change failed "
                     "(unreachable); it will be tried again"]
    assert [(s, r) for s, r, _d in shop.steps(number)] == [(STEP_JIRA, "done"),
                                                           (STEP_SNOW, "failed")]
    assert shop.outcome(number) is None  # not finished: the proposal stays open

    writers[STEP_SNOW].fail = None
    assert pass_of(writers=writers, mode="live") == [  # too soon: a failure waits a minute
        ]
    shop.backdate_executions("5 minutes")
    pass_of(writers=writers, mode="live")
    assert [(s, r) for s, r, _d in shop.steps(number)] == [
        (STEP_JIRA, "done"), (STEP_SNOW, "failed"), (STEP_SNOW, "done")]
    assert writers[STEP_JIRA].asked == 1  # step one was never asked again
    assert writers[STEP_SNOW].asked == 2
    assert shop.outcome(number) == "done"


def test_a_failure_in_step_one_stops_before_step_two(shop: Shop,
                                                     pass_of: Callable[..., list[str]],
                                                     writers: dict[str, Calls]) -> None:
    shop.file(decision="approve")
    writers[STEP_JIRA].fail = "rejected"
    pass_of(writers=writers, mode="live")
    assert writers[STEP_SNOW].asked == 0


def test_a_proposal_that_keeps_failing_is_closed_when_it_expires(
        shop: Shop, pass_of: Callable[..., list[str]], writers: dict[str, Calls]) -> None:
    number = shop.file(decision="approve", age="3 hours 59 minutes")
    writers[STEP_JIRA].fail = "unreachable"
    pass_of(writers=writers, mode="live", minutes=240)
    shop.backdate_executions("2 minutes")
    pass_of(writers=writers, mode="live", minutes=1)  # the window shrinks: now it is stale
    assert shop.outcome(number) == "failed"
    assert writers[STEP_JIRA].asked == 1


def test_expiry_after_step_one_is_partial(shop: Shop, pass_of: Callable[..., list[str]],
                                          writers: dict[str, Calls]) -> None:
    number = shop.file(decision="approve", age="3 hours 59 minutes")
    writers[STEP_SNOW].fail = "unreachable"
    pass_of(writers=writers, mode="live", minutes=240)
    pass_of(writers=writers, mode="live", minutes=1)
    assert shop.outcome(number) == "partial"
