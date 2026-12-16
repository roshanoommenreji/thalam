"""A denied, expired, refused or undecided proposal calls no outside system (SPEC-007-R10).

The writers here fail the test if they are touched at all, in live mode, where a call would
really go out. Each proposal still ends in the right outcome row."""
# covers: SPEC-007-R10

from __future__ import annotations

from collections.abc import Callable

from executor_world import NoCalls, Shop


def test_no_proposal_that_must_not_run_reaches_an_outside_system(
        shop: Shop, pass_of: Callable[..., list[str]], silent: dict[str, NoCalls]) -> None:
    denied = shop.file("3.1.0", decision="deny")
    expired = shop.file("3.2.0", decision="approve", age="5 hours")
    refused = shop.file("3.3.0", status="refused")
    undecided_old = shop.file("3.4.0", age="5 hours")
    undecided = shop.file("3.5.0", age="5 minutes")

    report = pass_of(writers=silent, mode="live")

    assert shop.outcome(denied) == "denied"
    assert shop.outcome(expired) == "expired"
    assert shop.outcome(refused) == "refused"
    assert shop.outcome(undecided_old) == "expired"
    assert shop.outcome(undecided) is None  # still inside its window: waiting, not closed
    assert len(report) == 4
    for number in (denied, expired, refused, undecided_old, undecided):
        assert shop.steps(number) == []  # not even a would_do row


def test_a_second_pass_does_nothing_more(shop: Shop, pass_of: Callable[..., list[str]],
                                         silent: dict[str, NoCalls]) -> None:
    shop.file("3.1.0", decision="deny")
    assert len(pass_of(writers=silent, mode="live")) == 1
    assert pass_of(writers=silent, mode="live") == []  # the outcome row closed it for good


def test_a_denial_is_final_even_if_approved_nowhere_else(shop: Shop,
                                                          pass_of: Callable[..., list[str]],
                                                          silent: dict[str, NoCalls]) -> None:
    number = shop.file("3.1.0", decision="deny", age="1 minute")
    pass_of(writers=silent, mode="live")
    assert shop.outcome(number) == "denied"
