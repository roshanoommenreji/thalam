"""The approver's loop: a card, a reminder, a louder message, an expiry, once each (SPEC-008)."""
# covers: SPEC-008-R1, SPEC-008-R5, SPEC-008-R7

from __future__ import annotations

import json

from approver_world import CHANNEL, World


def test_an_open_proposal_gets_one_card_with_buttons(world: World) -> None:
    number = world.file()
    world.loop().step()
    [post] = world.slack.posts
    assert post["channel"] == CHANNEL and post["thread_ts"] is None
    assert "payments-gw 3.3.0" in json.dumps(post["blocks"])
    assert [e["action_id"] for b in post["blocks"] if b["type"] == "actions"
            for e in b["elements"]] == ["thalam_approve", "thalam_deny"]
    assert world.notices(number) == ["card"]


def test_a_second_pass_sends_nothing(world: World) -> None:
    world.file()
    loop = world.loop()
    loop.step()
    loop.step()
    assert len(world.slack.posts) == 1


def test_a_restart_does_not_send_a_second_card(world: World) -> None:
    number = world.file()
    world.loop().step()
    world.loop().step()  # a new Loop, as after `make approver` is stopped and started again
    assert len(world.slack.posts) == 1 and world.notices(number) == ["card"]


def test_a_refused_proposal_gets_no_card(world: World) -> None:
    number = world.file(cls="never", status="refused")
    world.loop().step()
    assert world.slack.posts == [] and world.notices(number) == []


def test_a_decided_proposal_gets_no_card(world: World) -> None:
    number = world.file()
    world.decide(number)
    world.loop().step()
    assert world.slack.posts == [] and world.notices(number) == []


def test_the_reminder_is_a_reply_in_the_cards_thread(world: World) -> None:
    number = world.file()
    loop = world.loop()
    loop.step()
    world.age_to(number, 16)
    loop.step()
    card, reminder = world.slack.posts
    assert reminder["thread_ts"] == card["ts"] and "Reminder" in reminder["text"]
    assert reminder["broadcast"] is False
    assert world.notices(number) == ["card", "reminder"]


def test_the_louder_message_says_here_and_shows_in_the_channel(world: World) -> None:
    number = world.file()
    loop = world.loop()
    loop.step()
    world.age_to(number, 31)
    loop.step()
    card, louder = world.slack.posts
    assert "<!here>" in louder["text"] and louder["thread_ts"] == card["ts"]
    assert louder["broadcast"] is True
    assert world.notices(number) == ["card", "escalation"]  # the reminder was skipped, not queued


def test_after_four_hours_the_card_loses_its_buttons_and_says_expired(world: World) -> None:
    number = world.file()
    loop = world.loop()
    loop.step()
    world.age_to(number, 241)
    loop.step()
    [update] = world.slack.updates
    assert "expired" in update["text"] and all(b["type"] != "actions" for b in update["blocks"])
    assert "expired" in world.slack.posts[-1]["text"].lower()
    assert world.notices(number) == ["card", "expired"]


def test_a_decided_proposal_gets_no_reminder(world: World) -> None:
    number = world.file()
    loop = world.loop()
    loop.step()
    world.decide(number)
    world.age_to(number, 31)
    loop.step()
    assert len(world.slack.posts) == 1


def test_a_proposal_that_expired_before_any_card_gets_nothing(world: World) -> None:
    number = world.file(age=300)
    world.loop().step()
    assert world.slack.posts == [] and world.notices(number) == []


def test_slack_being_down_records_nothing_so_the_card_goes_when_it_is_back(
        world: World) -> None:
    number = world.file()
    world.slack.fail_posts = True
    loop = world.loop()
    loop.step()
    assert world.notices(number) == []
    world.slack.fail_posts = False
    loop.forget_failures()
    loop.step()
    assert world.notices(number) == ["card"]


def test_a_failing_post_is_not_retried_on_every_pass(world: World) -> None:
    world.file()
    world.slack.fail_posts = True
    loop = world.loop()
    loop.step()
    world.slack.fail_posts = False
    loop.step()  # still inside the pause after a failure
    assert world.slack.posts == []


def test_each_proposal_is_handled_on_its_own(world: World) -> None:
    first, second = world.file("3.3.0"), world.file("3.4.0")
    world.loop().step()
    assert len(world.slack.posts) == 2
    assert world.notices(first) == ["card"] and world.notices(second) == ["card"]
