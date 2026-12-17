"""A click on Approve or Deny becomes a decision, only for an allowed person (SPEC-008-R3, R4, R6).

Three things arrive with a click and nothing else is used: the Slack user ID, the button's action
id, and its value. The value must be a proposal number. Who the person is comes from the allow-list,
never from the click. The decision goes through the same code `make decide` uses, so four-eyes, the
expiry check and the one-decision-per-proposal key apply here exactly as there. The card to edit is
looked up from our own records, not taken from the click.

Whatever happens, the person who clicked gets one private line saying what happened.
"""

from __future__ import annotations

import re

from thalam_shared.approval import REASON_APPROVED, REASON_DENIED, Approvers
from thalam_shared.decisions import attempt

from thalam_approver import card, store
from thalam_approver.loop import Begin
from thalam_approver.slack_io import Slack, SlackError

_NUMBER = re.compile(r"[1-9][0-9]{0,8}")
_SLACK_ID = re.compile(r"U[A-Z0-9]{2,20}")
_VERDICT = {card.APPROVE: "approve", card.DENY: "deny"}
_REASON = {"approve": REASON_APPROVED, "deny": REASON_DENIED}


class Clicker:
    def __init__(self, begin: Begin, slack: Slack, approvers: Approvers, minutes: int,
                 *, four_eyes: bool = True, channel: str = "") -> None:
        self._begin, self._slack, self._approvers = begin, slack, approvers
        self._minutes, self._four_eyes, self._channel = minutes, four_eyes, channel

    def handle(self, slack_id: str, action: str, value: str) -> None:
        """Handle one button click. Never raises for bad input: it is ignored or answered."""
        verdict = _VERDICT.get(action)
        if verdict is None or not _NUMBER.fullmatch(value) or not _SLACK_ID.fullmatch(slack_id):
            return
        number = int(value)
        login = self._approvers.login_for(slack_id)
        with self._begin() as connection:
            found = store.card_for(connection, number)
            channel = found[2] if found else self._channel
            if login is None:
                store.record_refusal(connection, slack_id, number, verdict, "not on the allow-list")
                result = None
            else:
                result = attempt(connection, number, verdict, _REASON[verdict], login,
                                 self._minutes, four_eyes=self._four_eyes,
                                 same_as=self._approvers.other_identities(slack_id))
                if result.status == "four_eyes":
                    store.record_refusal(connection, slack_id, number, verdict, "four-eyes")
        if result is None:
            self._say(channel, slack_id, "You are not on the approvers list, so nothing was "
                      "decided. Ask Roshan to add your Slack ID to SLACK_APPROVERS.")
            return
        if result.status != "done":
            self._say(channel, slack_id, result.message)
            return
        self._say(channel, slack_id, result.message)
        if found is not None and login is not None:
            blocks, text = card.decided_card(number, found[0], found[1], verdict, login,
                                                found[4])
            try:
                self._slack.update(found[2], found[3], blocks, text)
            except SlackError:
                pass  # the decision is recorded; the card is a courtesy, and the final edit retries

    def _say(self, channel: str, slack_id: str, text: str) -> None:
        if not channel:
            return
        try:
            self._slack.whisper(channel, slack_id, text)
        except SlackError:
            pass
