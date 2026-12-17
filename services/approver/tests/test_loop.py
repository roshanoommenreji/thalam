"""The approver's loop: a card, a reminder, a louder message, an expiry, once each (SPEC-008)."""
# covers: SPEC-008-R1, SPEC-008-R5, SPEC-008-R7

from __future__ import annotations

import json

from approver_world import CHANNEL, World


def test_an_open_proposal_gets_one_card_with_buttons(desk: World) -> None:
    number = desk.file()
    desk.loop().step()
    [post] = desk.slack.posts
    assert post["channel"] == CHANNEL and post["thread_ts"] is None
    assert "payments-gw 3.3.0" in json.dumps(post["blocks"])
    assert [e["action_id"] for b in post["blocks"] if b["type"] == "actions"
            for e in b["elements"]] == ["thalam_approve", "thalam_deny"]
    assert desk.notices(number) == ["card"]


def test_a_second_pass_sends_nothing(desk: World) -> None:
    desk.file()
    loop = desk.loop()
    loop.step()
    loop.step()
    assert len(desk.slack.posts) == 1


def test_a_restart_does_not_send_a_second_card(desk: World) -> None:
    number = desk.file()
    desk.loop().step()
    desk.loop().step()  # a new Loop, as after `make approver` is stopped and started again
    assert len(desk.slack.posts) == 1 and desk.notices(number) == ["card"]


def test_a_refused_proposal_gets_no_card(desk: World) -> None:
    number = desk.file(cls="never", status="refused")
    desk.loop().step()
    assert desk.slack.posts == [] and desk.notices(number) == []


def test_a_decided_proposal_gets_no_card(desk: World) -> None:
    number = desk.file()
    desk.decide(number)
    desk.loop().step()
    assert desk.slack.posts == [] and desk.notices(number) == []


def test_the_reminder_is_a_reply_in_the_cards_thread(desk: World) -> None:
    number = desk.file()
    loop = desk.loop()
    loop.step()
    desk.age_to(number, 16)
    loop.step()
    card, reminder = desk.slack.posts
    assert reminder["thread_ts"] == card["ts"] and "Reminder" in reminder["text"]
    assert reminder["broadcast"] is False
    assert desk.notices(number) == ["card", "reminder"]


def test_the_louder_message_says_here_and_shows_in_the_channel(desk: World) -> None:
    number = desk.file()
    loop = desk.loop()
    loop.step()
    desk.age_to(number, 31)
    loop.step()
    card, louder = desk.slack.posts
    assert "<!here>" in louder["text"] and louder["thread_ts"] == card["ts"]
    assert louder["broadcast"] is True
    assert desk.notices(number) == ["card", "escalation"]  # the reminder was skipped, not queued


def test_after_four_hours_the_card_loses_its_buttons_and_says_expired(desk: World) -> None:
    number = desk.file()
    loop = desk.loop()
    loop.step()
    desk.age_to(number, 241)
    loop.step()
    [update] = desk.slack.updates
    assert "expired" in update["text"] and all(b["type"] != "actions" for b in update["blocks"])
    assert "expired" in desk.slack.posts[-1]["text"].lower()
    assert desk.notices(number) == ["card", "expired"]


def test_a_decided_proposal_gets_no_reminder(desk: World) -> None:
    number = desk.file()
    loop = desk.loop()
    loop.step()
    desk.decide(number)
    desk.age_to(number, 31)
    loop.step()
    assert len(desk.slack.posts) == 1


def test_a_proposal_that_expired_before_any_card_gets_nothing(desk: World) -> None:
    number = desk.file(age=300)
    desk.loop().step()
    assert desk.slack.posts == [] and desk.notices(number) == []


def test_slack_being_down_records_nothing_so_the_card_goes_when_it_is_back(
        desk: World) -> None:
    number = desk.file()
    desk.slack.fail_posts = True
    loop = desk.loop()
    loop.step()
    assert desk.notices(number) == []
    desk.slack.fail_posts = False
    loop.forget_failures()
    loop.step()
    assert desk.notices(number) == ["card"]


def test_a_failing_post_is_not_retried_on_every_pass(desk: World) -> None:
    desk.file()
    desk.slack.fail_posts = True
    loop = desk.loop()
    loop.step()
    desk.slack.fail_posts = False
    loop.step()  # still inside the pause after a failure
    assert desk.slack.posts == []


def test_each_proposal_is_handled_on_its_own(desk: World) -> None:
    first, second = desk.file("3.3.0"), desk.file("3.4.0")
    desk.loop().step()
    assert len(desk.slack.posts) == 2
    assert desk.notices(first) == ["card"] and desk.notices(second) == ["card"]
