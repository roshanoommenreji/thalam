"""The approver's clock: a card, a reminder, a louder message, an expiry, a final edit (SPEC-008).

`step()` looks at every open proposal once and does at most one thing for each. What it has said is
in `approval_notice`, written only after Slack accepted the message, so:
  - a restart never sends a card or a reminder twice (the unique key also stops two approvers);
  - if the process dies between Slack accepting a message and the notice being written, that one
    message may be sent again after the restart, never lost. A repeat is the safe side of that gap;
  - Slack being down records nothing, and the message goes when it is back.
A failed send is not retried on every pass: it waits `pause` seconds, so a Slack outage is not
hammered every few seconds.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractContextManager

from sqlalchemy import Connection
from thalam_shared.approval import Timings
from thalam_shared.outcomes import notice, words_for
from thalam_shared.proposals import (
    KIND_CLOSE,
    KIND_CLOSE_ISSUES,
    KIND_GO,
    KIND_NO_GO,
    KIND_PUBLISH,
)

from thalam_approver import card, schedule, store
from thalam_approver.slack_io import Slack, SlackError

Begin = Callable[[], AbstractContextManager[Connection]]


class Loop:
    def __init__(self, begin: Begin, slack: Slack, channel: str, timings: Timings, minutes: int,
                 clock: Callable[[], float] = time.monotonic, pause: float = 60.0) -> None:
        self._begin, self._slack, self._channel = begin, slack, channel
        self._timings, self._minutes = timings, minutes
        self._clock, self._pause = clock, pause
        self._failed: dict[tuple[int, str], float] = {}

    def forget_failures(self) -> None:
        self._failed.clear()

    def step(self) -> list[str]:
        """One pass. Returns a plain line for each thing it did or failed to do."""
        with self._begin() as connection:
            work = store.open_work(connection, self._minutes)
        report: list[str] = []
        for item in work:
            line = self._one(item)
            if line:
                report.append(line)
        return report

    def _one(self, w: store.Work) -> str | None:
        if w.outcome is not None and "final" not in w.sent:
            return self._send(w, "final") if w.card_ts else None
        kind = schedule.due(w.age, w.sent, self._timings,
                            decided=w.verdict is not None or w.outcome is not None)
        return self._send(w, kind) if kind else None

    def _send(self, w: store.Work, kind: str) -> str | None:
        key = (w.number, kind)
        last = self._failed.get(key)
        if last is not None and self._clock() - last < self._pause:
            return None
        try:
            ts = self._act(w, kind)
        except SlackError as exc:
            self._failed[key] = self._clock()
            return f"proposal {w.number}: {kind} not sent ({exc})"
        self._failed.pop(key, None)
        channel = w.card_channel or self._channel
        with self._begin() as connection:
            store.record_notice(connection, w.number, kind, channel, ts)
        return f"proposal {w.number}: {kind} sent"

    def _act(self, w: store.Work, kind: str) -> str:
        """Do the Slack side of one step and return the message time to record."""
        channel = w.card_channel or self._channel
        if kind == "card":
            go = (card.GoCard(w.kind, w.check_run_id or 0, w.run_age or 0, w.blocking)
                  if w.kind in (KIND_GO, KIND_NO_GO) else None)
            close = (card.CloseCard(w.kind, w.watch_run_id or 0, w.run_age or 0, w.signals)
                     if w.kind in (KIND_CLOSE, KIND_CLOSE_ISSUES) else None)
            publish = (card.PublishCard(w.notes_id, w.notes_hash)
                       if w.kind == KIND_PUBLISH else None)
            blocks, text = card.open_card(w.number, w.component, w.version, w.policy_class,
                                          w.filed_by, w.age, go, close, publish)
            return self._slack.post(channel, blocks, text)
        assert w.card_ts is not None  # schedule.due only returns later steps once a card exists
        thread = w.card_ts
        if kind == "reminder":
            return self._slack.post(channel, None,
                                    card.reminder_text(w.number, w.component, w.version, w.age),
                                    thread_ts=thread)
        if kind == "escalation":
            return self._slack.post(channel, None,
                                    card.escalation_text(w.number, w.component, w.version, w.age),
                                    thread_ts=thread, broadcast=True)
        result = "expired" if kind == "expired" else str(w.outcome)
        if result not in words_for(w.kind):
            raise SlackError("an outcome with no words")
        blocks, text = card.final_card(w.number, w.component, w.version, result, w.kind)
        try:
            self._slack.update(channel, thread, blocks, text)
        except SlackError:
            pass  # the thread message below still says it; nothing is lost
        else:
            if kind == "final":
                return thread  # the edit was the message: its time is the card's
        return self._slack.post(channel, None,
                                notice(result, w.component, w.version, w.number, w.kind),
                                thread_ts=thread)
