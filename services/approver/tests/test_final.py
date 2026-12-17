"""When the outcome is recorded the card says what happened (SPEC-008-R13)."""
# covers: SPEC-008-R13

from __future__ import annotations

import pytest
from approver_world import World
from thalam_shared.outcomes import OUTCOME_WORDS


@pytest.mark.parametrize("result", ["done", "denied", "expired", "partial", "failed"])
def test_the_card_is_edited_to_the_outcome_in_fixed_words(world: World, result: str) -> None:
    number = world.file()
    loop = world.loop()
    loop.step()
    world.decide(number, "deny" if result == "denied" else "approve")
    world.outcome(number, result)
    loop.step()
    [update] = world.slack.updates
    assert OUTCOME_WORDS[result] in update["text"]
    assert all(b["type"] != "actions" for b in update["blocks"])
    assert update["ts"] == world.slack.posts[0]["ts"]
    assert world.notices(number) == ["card", "final"]


def test_no_outcome_yet_means_no_final_edit(world: World) -> None:
    number = world.file()
    loop = world.loop()
    loop.step()
    world.decide(number)
    loop.step()
    assert world.slack.updates == [] and world.notices(number) == ["card"]


def test_the_final_edit_happens_once(world: World) -> None:
    number = world.file()
    loop = world.loop()
    loop.step()
    world.decide(number)
    world.outcome(number)
    loop.step()
    loop.step()
    world.loop().step()  # and not after a restart either
    assert len(world.slack.updates) == 1 and world.notices(number) == ["card", "final"]


def test_if_the_card_cannot_be_edited_one_message_goes_in_its_thread(world: World) -> None:
    number = world.file()
    loop = world.loop()
    loop.step()
    world.decide(number)
    world.outcome(number, "done")
    world.slack.fail_updates = True
    loop.step()
    card, fallback = world.slack.posts
    assert fallback["thread_ts"] == card["ts"] and OUTCOME_WORDS["done"] in fallback["text"]
    assert world.notices(number) == ["card", "final"]


def test_an_outcome_with_no_card_is_left_alone(world: World) -> None:
    """The approver was never there for this one (an old proposal): nothing to edit or say."""
    number = world.file()
    world.decide(number)
    world.outcome(number)
    world.loop().step()
    assert world.slack.posts == [] and world.slack.updates == []
    assert world.notices(number) == []
