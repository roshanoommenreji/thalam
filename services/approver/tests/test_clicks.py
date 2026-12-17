"""A click becomes a decision, only if an allowed person made it (SPEC-008-R3, R4, R6, R12)."""
# covers: SPEC-008-R3, SPEC-008-R4, SPEC-008-R6, SPEC-008-R12

from __future__ import annotations

import pytest
from approver_world import CHANNEL, World
from sqlalchemy import text
from thalam_approver.clicks import Clicker
from thalam_shared.approval import Approvers

ALICE, BOB, STRANGER = "U0ALICE01", "U0BOB0001", "U0STRANGE"
ALLOWED = Approvers.parse(f"{ALICE}=alice,{BOB}=bob")


def clicker(world: World, *, four_eyes: bool = True) -> Clicker:
    return Clicker(world.begin, world.slack, ALLOWED, 240, four_eyes=four_eyes, channel=CHANNEL)


def click(world: World, who: str, number: int, action: str = "thalam_approve",
          value: str | None = None) -> None:
    clicker(world).handle(who, action, str(number) if value is None else value)


def decisions(world: World, number: int) -> list[tuple[str, str]]:
    world.as_role(None)
    rows = world.db.execute(text("SELECT verdict, decided_by FROM decision WHERE proposal_id = :p"),
                            {"p": number})
    return [(v, by) for v, by in rows]


def audits(world: World) -> list[tuple[str, str, str]]:
    world.as_role(None)
    rows = world.db.execute(text("SELECT actor, question, verdict FROM audit_event"
                                 " WHERE lookup = 'approval_click' ORDER BY id"))
    return [(a, q, v) for a, q, v in rows]


def carded(world: World, **kwargs: object) -> int:
    number = world.file(**kwargs)  # type: ignore[arg-type]
    world.loop().step()
    return number


def test_an_allowed_person_approves_and_the_card_loses_its_buttons(world: World) -> None:
    number = carded(world)
    click(world, ALICE, number)
    assert decisions(world, number) == [("approve", "alice")]
    [update] = world.slack.updates
    assert "approved" in update["text"] and "alice" in update["text"]
    assert all(b["type"] != "actions" for b in update["blocks"])
    assert update["ts"] == world.slack.posts[0]["ts"]


def test_deny_is_recorded_as_deny(world: World) -> None:
    number = carded(world)
    click(world, ALICE, number, "thalam_deny")
    assert decisions(world, number) == [("deny", "alice")]


def test_the_reason_says_it_came_from_slack(world: World) -> None:
    number = carded(world)
    click(world, ALICE, number)
    world.as_role(None)
    [(reason,)] = world.db.execute(text("SELECT reason FROM decision WHERE proposal_id = :p"),
                                   {"p": number}).all()
    assert reason == "approved in Slack"


def test_someone_not_on_the_list_decides_nothing_and_is_recorded(world: World) -> None:
    number = carded(world)
    click(world, STRANGER, number)
    assert decisions(world, number) == []
    assert world.slack.updates == []
    assert audits(world) == [(STRANGER, f"approve proposal {number}", "not on the allow-list")]
    [whisper] = world.slack.whispers
    assert whisper["user"] == STRANGER and "not on the approvers list" in whisper["text"]


def test_the_filer_cannot_approve_their_own_proposal(world: World) -> None:
    number = carded(world, filed_by="alice")
    click(world, ALICE, number)
    assert decisions(world, number) == []
    assert audits(world) == [(ALICE, f"approve proposal {number}", "four-eyes")]
    assert "four-eyes" in world.slack.whispers[0]["text"]


def test_with_four_eyes_off_the_filer_may_and_the_reason_says_so(world: World) -> None:
    number = carded(world, filed_by="alice")
    clicker(world, four_eyes=False).handle(ALICE, "thalam_approve", str(number))
    world.as_role(None)
    [(reason,)] = world.db.execute(text("SELECT reason FROM decision WHERE proposal_id = :p"),
                                   {"p": number}).all()
    assert decisions(world, number) == [("approve", "alice")] and "four-eyes off" in reason


def test_a_second_click_does_not_decide_twice(world: World) -> None:
    number = carded(world)
    click(world, ALICE, number)
    click(world, BOB, number, "thalam_deny")
    assert decisions(world, number) == [("approve", "alice")]
    assert "cannot be decided" in world.slack.whispers[-1]["text"]


def test_a_click_on_an_expired_proposal_is_refused_and_says_why(world: World) -> None:
    number = carded(world)
    world.age_to(number, 241)
    click(world, ALICE, number)
    assert decisions(world, number) == []
    assert "expired" in world.slack.whispers[-1]["text"]


@pytest.mark.parametrize("value", ["", "abc", "-1", "0", "1; DROP TABLE decision", "1 2",
                                   "9" * 30, "١٢٣"])
def test_a_button_value_that_is_not_a_proposal_number_is_ignored(world: World, value: str) -> None:
    number = carded(world)
    click(world, ALICE, number, value=value)
    assert decisions(world, number) == [] and world.slack.updates == []


@pytest.mark.parametrize("action", ["", "thalam_both", "approve", "THALAM_APPROVE"])
def test_an_unknown_button_is_ignored(world: World, action: str) -> None:
    number = carded(world)
    click(world, ALICE, number, action)
    assert decisions(world, number) == []


def test_a_click_for_a_proposal_that_does_not_exist_is_answered_not_crashed(world: World) -> None:
    click(world, ALICE, 424242)
    assert "no proposal" in world.slack.whispers[-1]["text"]


def test_a_slack_failure_after_the_decision_does_not_undo_it(world: World) -> None:
    number = carded(world)
    world.slack.fail_updates = True
    click(world, ALICE, number)
    assert decisions(world, number) == [("approve", "alice")]  # recorded; the card edit is a nicety


def test_an_empty_allow_list_refuses_every_click(world: World) -> None:
    number = carded(world)
    Clicker(world.begin, world.slack, Approvers.parse(""), 240).handle(
        ALICE, "thalam_approve", str(number))
    assert decisions(world, number) == []


def test_a_malformed_slack_user_id_is_not_written_to_the_audit_trail(world: World) -> None:
    number = carded(world)
    click(world, "U1<!channel>", number)
    assert audits(world) == []
