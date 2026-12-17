"""When the outcome is recorded the card says what happened (SPEC-008-R13)."""
# covers: SPEC-008-R13

from __future__ import annotations

import pytest
from approver_world import World
from thalam_shared.outcomes import OUTCOME_WORDS


@pytest.mark.parametrize("result", ["done", "denied", "expired", "partial", "failed"])
def test_the_card_is_edited_to_the_outcome_in_fixed_words(desk: World, result: str) -> None:
    number = desk.file()
    loop = desk.loop()
    loop.step()
    desk.decide(number, "deny" if result == "denied" else "approve")
    desk.outcome(number, result)
    loop.step()
    [update] = desk.slack.updates
    assert OUTCOME_WORDS[result] in update["text"]
    assert all(b["type"] != "actions" for b in update["blocks"])
    assert update["ts"] == desk.slack.posts[0]["ts"]
    assert desk.notices(number) == ["card", "final"]


def test_no_outcome_yet_means_no_final_edit(desk: World) -> None:
    number = desk.file()
    loop = desk.loop()
    loop.step()
    desk.decide(number)
    loop.step()
    assert desk.slack.updates == [] and desk.notices(number) == ["card"]


def test_the_final_edit_happens_once(desk: World) -> None:
    number = desk.file()
    loop = desk.loop()
    loop.step()
    desk.decide(number)
    desk.outcome(number)
    loop.step()
    loop.step()
    desk.loop().step()  # and not after a restart either
    assert len(desk.slack.updates) == 1 and desk.notices(number) == ["card", "final"]


def test_if_the_card_cannot_be_edited_one_message_goes_in_its_thread(desk: World) -> None:
    number = desk.file()
    loop = desk.loop()
    loop.step()
    desk.decide(number)
    desk.outcome(number, "done")
    desk.slack.fail_updates = True
    loop.step()
    card, fallback = desk.slack.posts
    assert fallback["thread_ts"] == card["ts"] and OUTCOME_WORDS["done"] in fallback["text"]
    assert desk.notices(number) == ["card", "final"]


def test_an_outcome_with_no_card_is_left_alone(desk: World) -> None:
    """The approver was never there for this one (an old proposal): nothing to edit or say."""
    number = desk.file()
    desk.decide(number)
    desk.outcome(number)
    desk.loop().step()
    assert desk.slack.posts == [] and desk.slack.updates == []
    assert desk.notices(number) == []
