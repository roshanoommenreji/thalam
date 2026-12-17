"""The Slack card: fixed words, validated values, buttons with only a number (SPEC-008-R5, R12)."""
# covers: SPEC-008-R5, SPEC-008-R12

from __future__ import annotations

import json
from typing import Any

import pytest
from thalam_approver import card


def _buttons(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for b in blocks if b["type"] == "actions" for e in b["elements"]]


def test_the_open_card_has_the_facts_and_two_buttons() -> None:
    blocks, text = card.open_card(409, "payments-gw", "3.3.0", "ask", "alice", 0)
    flat = json.dumps(blocks)
    assert "payments-gw 3.3.0" in flat and "409" in flat and "alice" in flat and "ask" in flat
    assert "409" in text and "payments-gw 3.3.0" in text  # the plain fallback says it too
    assert [b["action_id"] for b in _buttons(blocks)] == ["thalam_approve", "thalam_deny"]


def test_a_button_carries_only_the_proposal_number() -> None:
    blocks, _ = card.open_card(409, "payments-gw", "3.3.0", "ask", "alice", 3)
    assert [b["value"] for b in _buttons(blocks)] == ["409", "409"]
    # Nothing else a person or Slack could use to steer a click: no URL, no extra fields.
    for button in _buttons(blocks):
        assert set(button) <= {"type", "action_id", "value", "text", "style"}


@pytest.mark.parametrize("args", [
    (1, "Bad Name; <!channel>", "1.0.0", "ask", "alice", 0),   # a component is a-z0-9-
    (1, "payments-gw", "1.0", "ask", "alice", 0),
    (1, "payments-gw", "1.0.0", "ask", "al*ice_<!here>", 0),   # an identity has no markup
    (1, "payments-gw", "1.0.0", "ask", "al:ice", 0),
    (1, "payments-gw", "1.0.0", "auto", "alice", 0),           # there is no auto
    (0, "payments-gw", "1.0.0", "ask", "alice", 0),            # not a proposal number
    (1, "payments-gw", "1.0.0", "ask", "alice", -1),
])
def test_the_card_refuses_anything_unvalidated(args: tuple[Any, ...]) -> None:
    with pytest.raises(ValueError):
        card.open_card(*args)


def test_a_decided_card_has_no_buttons_and_says_who_and_what() -> None:
    blocks, text = card.decided_card(409, "payments-gw", "3.3.0", "approve", "alice")
    assert _buttons(blocks) == []
    assert "approved" in text and "alice" in text and "409" in text
    deny, deny_text = card.decided_card(409, "payments-gw", "3.3.0", "deny", "alice")
    assert "denied" in deny_text and _buttons(deny) == []


@pytest.mark.parametrize("result", ["done", "denied", "expired", "partial", "failed", "refused"])
def test_the_final_card_says_the_outcome_in_fixed_words(result: str) -> None:
    from thalam_shared.outcomes import OUTCOME_WORDS

    blocks, text = card.final_card(409, "payments-gw", "3.3.0", result)
    assert _buttons(blocks) == []
    assert OUTCOME_WORDS[result] in text and OUTCOME_WORDS[result] in json.dumps(blocks)


def test_the_expired_card_has_no_buttons() -> None:
    blocks, text = card.final_card(409, "payments-gw", "3.3.0", "expired")
    assert _buttons(blocks) == [] and "expired" in text


def test_reminder_and_escalation_are_fixed_words_and_only_the_louder_one_notifies_here() -> None:
    reminder = card.reminder_text(409, "payments-gw", "3.3.0", 16)
    louder = card.escalation_text(409, "payments-gw", "3.3.0", 31)
    assert "409" in reminder and "<!here>" not in reminder
    assert "<!here>" in louder and "409" in louder


def test_a_notice_for_a_bad_release_is_refused_too() -> None:
    with pytest.raises(ValueError):
        card.reminder_text(1, "Bad Name", "1.0.0", 16)
