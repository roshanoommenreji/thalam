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


def clicker(desk: World, *, four_eyes: bool = True) -> Clicker:
    return Clicker(desk.begin, desk.slack, ALLOWED, 240, four_eyes=four_eyes, channel=CHANNEL)


def click(desk: World, who: str, number: int, action: str = "thalam_approve",
          value: str | None = None) -> None:
    clicker(desk).handle(who, action, str(number) if value is None else value)


def decisions(desk: World, number: int) -> list[tuple[str, str]]:
    desk.as_role(None)
    rows = desk.db.execute(text("SELECT verdict, decided_by FROM decision WHERE proposal_id = :p"),
                            {"p": number})
    return [(v, by) for v, by in rows]


def audits(desk: World) -> list[tuple[str, str, str]]:
    desk.as_role(None)
    rows = desk.db.execute(text("SELECT actor, question, verdict FROM audit_event"
                                 " WHERE lookup = 'approval_click' ORDER BY id"))
    return [(a, q, v) for a, q, v in rows]


def carded(desk: World, **kwargs: object) -> int:
    number = desk.file(**kwargs)  # type: ignore[arg-type]
    desk.loop().step()
    return number


def test_an_allowed_person_approves_and_the_card_loses_its_buttons(desk: World) -> None:
    number = carded(desk)
    click(desk, ALICE, number)
    assert decisions(desk, number) == [("approve", "alice")]
    [update] = desk.slack.updates
    assert "approved" in update["text"] and "alice" in update["text"]
    assert all(b["type"] != "actions" for b in update["blocks"])
    assert update["ts"] == desk.slack.posts[0]["ts"]


def test_deny_is_recorded_as_deny(desk: World) -> None:
    number = carded(desk)
    click(desk, ALICE, number, "thalam_deny")
    assert decisions(desk, number) == [("deny", "alice")]


def test_the_reason_says_it_came_from_slack(desk: World) -> None:
    number = carded(desk)
    click(desk, ALICE, number)
    desk.as_role(None)
    [(reason,)] = desk.db.execute(text("SELECT reason FROM decision WHERE proposal_id = :p"),
                                   {"p": number}).all()
    assert reason == "approved in Slack"


def test_someone_not_on_the_list_decides_nothing_and_is_recorded(desk: World) -> None:
    number = carded(desk)
    click(desk, STRANGER, number)
    assert decisions(desk, number) == []
    assert desk.slack.updates == []
    assert audits(desk) == [(STRANGER, f"approve proposal {number}", "not on the allow-list")]
    [whisper] = desk.slack.whispers
    assert whisper["user"] == STRANGER and "not on the approvers list" in whisper["text"]


def test_the_filer_cannot_approve_their_own_proposal(desk: World) -> None:
    number = carded(desk, filed_by="alice")
    click(desk, ALICE, number)
    assert decisions(desk, number) == []
    assert audits(desk) == [(ALICE, f"approve proposal {number}", "four-eyes")]
    assert "four-eyes" in desk.slack.whispers[0]["text"]


def test_with_four_eyes_off_the_filer_may_and_the_reason_says_so(desk: World) -> None:
    number = carded(desk, filed_by="alice")
    clicker(desk, four_eyes=False).handle(ALICE, "thalam_approve", str(number))
    desk.as_role(None)
    [(reason,)] = desk.db.execute(text("SELECT reason FROM decision WHERE proposal_id = :p"),
                                   {"p": number}).all()
    assert decisions(desk, number) == [("approve", "alice")] and "four-eyes off" in reason


def test_a_second_click_does_not_decide_twice(desk: World) -> None:
    number = carded(desk)
    click(desk, ALICE, number)
    click(desk, BOB, number, "thalam_deny")
    assert decisions(desk, number) == [("approve", "alice")]
    assert "cannot be decided" in desk.slack.whispers[-1]["text"]


def test_a_click_on_an_expired_proposal_is_refused_and_says_why(desk: World) -> None:
    number = carded(desk)
    desk.age_to(number, 241)
    click(desk, ALICE, number)
    assert decisions(desk, number) == []
    assert "expired" in desk.slack.whispers[-1]["text"]


@pytest.mark.parametrize("value", ["", "abc", "-1", "0", "1; DROP TABLE decision", "1 2",
                                   "9" * 30, "١٢٣"])
def test_a_button_value_that_is_not_a_proposal_number_is_ignored(desk: World, value: str) -> None:
    number = carded(desk)
    click(desk, ALICE, number, value=value)
    assert decisions(desk, number) == [] and desk.slack.updates == []


@pytest.mark.parametrize("action", ["", "thalam_both", "approve", "THALAM_APPROVE"])
def test_an_unknown_button_is_ignored(desk: World, action: str) -> None:
    number = carded(desk)
    click(desk, ALICE, number, action)
    assert decisions(desk, number) == []


def test_a_click_for_a_proposal_that_does_not_exist_is_answered_not_crashed(desk: World) -> None:
    click(desk, ALICE, 424242)
    assert "no proposal" in desk.slack.whispers[-1]["text"]


def test_a_slack_failure_after_the_decision_does_not_undo_it(desk: World) -> None:
    number = carded(desk)
    desk.slack.fail_updates = True
    click(desk, ALICE, number)
    assert decisions(desk, number) == [("approve", "alice")]  # recorded; the card edit is a nicety


def test_an_empty_allow_list_refuses_every_click(desk: World) -> None:
    number = carded(desk)
    Clicker(desk.begin, desk.slack, Approvers.parse(""), 240).handle(
        ALICE, "thalam_approve", str(number))
    assert decisions(desk, number) == []


def test_a_malformed_slack_user_id_is_not_written_to_the_audit_trail(desk: World) -> None:
    number = carded(desk)
    click(desk, "U1<!channel>", number)
    assert audits(desk) == []


def test_the_web_filer_cannot_approve_their_own_proposal_under_another_identity(
        desk: World) -> None:
    oid = "11111111-aaaa-bbbb-cccc-ddddeeeeffff"
    number = carded(desk, filed_by=oid)  # the web chat files under the Entra object id
    both = Approvers.parse(f"{ALICE}=alice+{oid},{BOB}=bob")
    Clicker(desk.begin, desk.slack, both, 240, channel=CHANNEL).handle(
        ALICE, "thalam_approve", str(number))
    assert decisions(desk, number) == []
    assert audits(desk) == [(ALICE, f"approve proposal {number}", "four-eyes")]
    Clicker(desk.begin, desk.slack, both, 240, channel=CHANNEL).handle(
        BOB, "thalam_approve", str(number))
    assert decisions(desk, number) == [("approve", "bob")]
