"""Which message is due now (SPEC-008-R7): one card, a reminder, a louder message, an expiry."""
# covers: SPEC-008-R7

from __future__ import annotations

from thalam_approver import schedule
from thalam_shared.approval import Timings

T = Timings(15, 30, 240)


def due(age: int, sent: set[str], decided: bool = False) -> str | None:
    return schedule.due(age, frozenset(sent), T, decided=decided)


def test_a_new_proposal_gets_its_card_first() -> None:
    assert due(0, set()) == "card"
    assert due(10, set()) == "card"


def test_nothing_is_due_between_steps() -> None:
    assert due(10, {"card"}) is None
    assert due(20, {"card", "reminder"}) is None


def test_the_reminder_comes_at_the_reminder_time() -> None:
    assert due(14, {"card"}) is None
    assert due(15, {"card"}) == "reminder"
    assert due(16, {"card"}) == "reminder"


def test_the_louder_message_comes_at_the_escalate_time() -> None:
    assert due(30, {"card", "reminder"}) == "escalation"


def test_after_downtime_only_the_latest_due_step_is_sent() -> None:
    assert due(31, {"card"}) == "escalation"          # the reminder is skipped, not queued
    assert due(241, {"card"}) == "expired"            # so are both of them
    assert due(241, {"card", "reminder"}) == "expired"


def test_a_step_already_sent_is_never_sent_again() -> None:
    assert due(31, {"card", "reminder", "escalation"}) is None
    assert due(300, {"card", "reminder", "escalation", "expired"}) is None
    assert due(0, {"card"}) is None


def test_a_missed_card_is_still_sent_first_even_when_late() -> None:
    """If the approver was down when the proposal was filed, the card comes before any nag: a
    reminder in the thread of a card that does not exist would have nowhere to go."""
    assert due(20, set()) == "card"
    assert due(239, set()) == "card"


def test_a_proposal_that_expired_with_no_card_gets_nothing() -> None:
    """Nobody could have decided it, and a card now would offer buttons that do nothing."""
    assert due(240, set()) is None
    assert due(500, set()) is None


def test_a_decided_proposal_gets_nothing() -> None:
    for age in (0, 16, 31, 241):
        assert due(age, {"card"}, decided=True) is None
    assert due(0, set(), decided=True) is None
