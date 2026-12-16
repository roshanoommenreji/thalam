"""dry-run records what would happen and calls nothing; only live calls out (SPEC-007-R8)."""
# covers: SPEC-007-R8

from __future__ import annotations

from collections.abc import Callable

import pytest
from executor_world import Calls, NoCalls, Shop
from thalam_executor import run
from thalam_executor.__main__ import mode_from
from thalam_shared.env import MissingSetting
from thalam_shared.proposals import STEP_JIRA, STEP_SNOW


def test_dry_run_is_the_default() -> None:
    def unset(name: str) -> str:
        raise MissingSetting(name)

    assert mode_from(unset) == "dry-run"
    assert mode_from(lambda name: "dry-run") == "dry-run"
    assert mode_from(lambda name: "live") == "live"


@pytest.mark.parametrize("word", ["LIVE", "Live", "yes", "true", "1", "dryrun", "dry_run", " live"])
def test_anything_but_the_two_words_is_refused(word: str) -> None:
    with pytest.raises(ValueError, match="EXECUTOR_MODE must be"):
        mode_from(lambda name: word)


def test_dry_run_writes_would_do_rows_and_calls_nothing(shop: Shop,
                                                        pass_of: Callable[..., list[str]],
                                                        silent: dict[str, NoCalls]) -> None:
    number = shop.file(decision="approve")
    report = pass_of(writers=silent, mode="dry-run")
    assert shop.steps(number) == [(STEP_JIRA, "would_do", "dry-run"),
                                  (STEP_SNOW, "would_do", "dry-run")]
    assert report == [f"proposal {number} (payments-gw 3.3.0): would do jira.create_version; "
                      "would do servicenow.create_change"]
    assert shop.outcome(number) is None  # a dry run leaves the proposal open for a live run


def test_dry_run_needs_no_writers_at_all(shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = shop.file(decision="approve")
    pass_of(writers=None, mode="dry-run")
    assert len(shop.steps(number)) == 2


def test_dry_run_does_not_repeat_itself(shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    number = shop.file(decision="approve")
    pass_of(mode="dry-run")
    assert pass_of(mode="dry-run") == [f"proposal {number} (payments-gw 3.3.0): nothing to do"]
    assert len(shop.steps(number)) == 2  # not four


def test_a_live_pass_after_a_dry_run_does_the_real_work(
        shop: Shop, pass_of: Callable[..., list[str]], writers: dict[str, Calls]) -> None:
    number = shop.file(decision="approve")
    pass_of(mode="dry-run")
    assert all(w.asked == 0 for w in writers.values())
    pass_of(writers=writers, mode="live")
    assert [w.asked for w in writers.values()] == [1, 1]
    assert shop.outcome(number) == "done"
    assert [r for _s, r, _d in shop.steps(number)] == ["would_do", "would_do", "done", "done"]


def test_live_mode_calls_each_writer_once_in_order(
        shop: Shop, pass_of: Callable[..., list[str]], writers: dict[str, Calls]) -> None:
    number = shop.file(decision="approve")
    pass_of(writers=writers, mode="live")
    assert shop.steps(number) == [(STEP_JIRA, "done", "made"), (STEP_SNOW, "done", "made")]
    assert shop.outcome(number) == "done"


def test_an_unknown_mode_or_live_without_writers_is_refused(
        shop: Shop, pass_of: Callable[..., list[str]]) -> None:
    shop.file(decision="approve")
    with pytest.raises(ValueError, match="EXECUTOR_MODE must be"):
        pass_of(mode="whatever")
    with pytest.raises(ValueError, match="live mode needs the writers"):
        pass_of(writers=None, mode="live")
    assert run.MODES == ("dry-run", "live")
