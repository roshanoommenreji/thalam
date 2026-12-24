"""Alerts on the app itself, from its own audit rows (SPEC-019-R2, R3, R4, R5).

Cost alerts live in Azure (ADR-0014). This watches how the chat is behaving: are turns failing,
being refused, having their summary dropped, or taking too long. It reads five vocabulary columns of
`audit_event` (never the question, the actor or the thread) over a window, says which rules fire,
and posts one Slack message when a rule starts to fire and one when it clears. What it has said is
in `alert_state`, so a restart repeats nothing. A message holds numbers and a rule's name, so a
person's words cannot ride into Slack.

It shares the approver's process and Slack token and shares nothing else: a failure here is caught
by the caller and never stops an approval card. Each round writes a `heartbeat` row;
`staging-verify` fails when it is old, because a broken loop would otherwise look like a quiet
app.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from sqlalchemy import Connection, text
from thalam_shared.env import MissingSetting, setting

from thalam_approver.slack_io import Slack, SlackError

Begin = Callable[[], AbstractContextManager[Connection]]
RULES = ("failure", "refusals", "dropped", "slow")
EVERY_SECONDS = 300.0  # evaluated every 5 minutes


@dataclass(frozen=True)
class Lines:
    """Where each rule trips. A rule needs at least `min_turns` in the window, so one bad turn
    never alerts. To turn a rule off set its line where it never trips (100 %, or a long time)."""

    window: int = 15
    min_turns: int = 5
    failure: float = 20.0
    refusals: float = 50.0
    dropped: float = 50.0
    slow_seconds: float = 90.0

    def __post_init__(self) -> None:
        if not 1 <= self.window <= 1440 or self.min_turns < 1:
            raise ValueError("ALERT_WINDOW_MINUTES is 1 to 1440 and ALERT_MIN_TURNS at least 1")
        if not all(0 <= p <= 100 for p in (self.failure, self.refusals, self.dropped)):
            raise ValueError("an alert percentage is from 0 to 100")
        if self.slow_seconds <= 0:
            raise ValueError("ALERT_SLOW_SECONDS must be above 0")


def _number(name: str, default: float, read: Callable[[str], str]) -> float:
    try:
        raw = read(name)
    except MissingSetting:
        return default
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number") from None


def lines_from_settings(read: Callable[[str], str] = setting) -> Lines:
    d = Lines()
    return Lines(int(_number("ALERT_WINDOW_MINUTES", d.window, read)),
                 int(_number("ALERT_MIN_TURNS", d.min_turns, read)),
                 _number("ALERT_FAILURE_PERCENT", d.failure, read),
                 _number("ALERT_REFUSAL_PERCENT", d.refusals, read),
                 _number("ALERT_DROPPED_PERCENT", d.dropped, read),
                 _number("ALERT_SLOW_SECONDS", d.slow_seconds, read))


@dataclass(frozen=True)
class Window:
    """What the audit rows of the window add up to."""

    turns: int = 0  # finished turns
    failed: int = 0  # ended `unavailable`
    refused: int = 0  # refused by the input screen
    summaries: int = 0  # turns whose model summary was judged
    dropped: int = 0  # of those, summaries the reply check dropped
    timed: int = 0  # turns with a recorded duration
    p95_ms: float = 0.0


# A turn is its last row: a plain answered row with verdict "-" is the facts, shown before the
# summary is judged, and the summary's own row follows. Approval clicks and the purge write audit
# rows too; they are not chat turns. All four columns used here are vocabulary the code chose.
WINDOW_SQL = text("""
    WITH turn AS (
        SELECT outcome, verdict, ms FROM audit_event
        WHERE at > now() - make_interval(mins => :window)
          AND lookup NOT IN ('approval_click', 'retention')
          AND NOT (outcome = 'answered' AND verdict = '-')
    )
    SELECT count(*) AS turns,
           count(*) FILTER (WHERE outcome = 'unavailable') AS failed,
           count(*) FILTER (WHERE outcome = 'refused' AND verdict LIKE 'blocked%') AS refused,
           count(*) FILTER (WHERE outcome = 'answered') AS summaries,
           count(*) FILTER (WHERE outcome = 'answered' AND verdict LIKE 'dropped%') AS dropped,
           count(ms) AS timed,
           coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY ms), 0) AS p95
    FROM turn
""")


def read_window(connection: Connection, minutes: int) -> Window:
    r = connection.execute(WINDOW_SQL, {"window": minutes}).one()
    return Window(int(r.turns), int(r.failed), int(r.refused), int(r.summaries), int(r.dropped),
                  int(r.timed), float(r.p95))


def _pct(part: int, whole: int) -> float:
    return 100.0 * part / whole if whole else 0.0


def fires(w: Window, lines: Lines) -> dict[str, str]:
    """The rules that fire, each with its numbers. Strictly above the line, and only with at least
    `min_turns` of the kind of turn the rule is about."""
    found: dict[str, str] = {}
    if w.turns >= lines.min_turns and _pct(w.failed, w.turns) > lines.failure:
        found["failure"] = (f"{w.failed} of {w.turns} turns ({_pct(w.failed, w.turns):.0f}%) "
                            f"ended with no answer (line {lines.failure:g}%)")
    if w.turns >= lines.min_turns and _pct(w.refused, w.turns) > lines.refusals:
        found["refusals"] = (f"{w.refused} of {w.turns} turns ({_pct(w.refused, w.turns):.0f}%) "
                             f"were refused by the input screen (line {lines.refusals:g}%)")
    if w.summaries >= lines.min_turns and _pct(w.dropped, w.summaries) > lines.dropped:
        found["dropped"] = (f"{w.dropped} of {w.summaries} model summaries "
                            f"({_pct(w.dropped, w.summaries):.0f}%) were dropped by the reply "
                            f"check (line {lines.dropped:g}%)")
    if w.timed >= lines.min_turns and w.p95_ms / 1000 > lines.slow_seconds:
        found["slow"] = (f"the slowest 5% of {w.timed} turns took {w.p95_ms / 1000:.0f} seconds "
                         f"or more (line {lines.slow_seconds:g} seconds)")
    return found


def raised(rule: str, numbers: str, window: int) -> str:
    return f":rotating_light: Thalam alert, {rule}: {numbers}, in the last {window} minutes."


def cleared(rule: str, window: int) -> str:
    return (f":white_check_mark: Thalam alert cleared, {rule}: back within its line over "
            f"{window} minutes.")


class AlertLoop:
    def __init__(self, begin: Begin, slack: Slack, channel: str, lines: Lines,
                 clock: Callable[[], float] = time.monotonic,
                 every: float = EVERY_SECONDS) -> None:
        self._begin, self._slack, self._channel, self._lines = begin, slack, channel, lines
        self._clock, self._every = clock, every
        self._next = 0.0

    def step(self) -> list[str]:
        """One round, if it is due. Returns a plain line for each thing it said or failed to say."""
        now = self._clock()
        if now < self._next:
            return []
        self._next = now + self._every
        with self._begin() as connection:
            window = read_window(connection, self._lines.window)
            before = {r: bool(f) for r, f in connection.execute(text(
                "SELECT rule, firing FROM alert_state WHERE rule <> 'heartbeat'")).all()}
        now_firing = fires(window, self._lines)
        report: list[str] = []
        for rule in RULES:
            is_on, was_on = rule in now_firing, before.get(rule, False)
            if is_on == was_on:
                continue
            message = (raised(rule, now_firing[rule], self._lines.window) if is_on
                       else cleared(rule, self._lines.window))
            try:
                self._slack.post(self._channel, None, message)
            except SlackError as exc:
                report.append(f"alert {rule}: not sent ({exc}); will try again")
                continue  # state unchanged: the next round says it
            with self._begin() as connection:
                self._remember(connection, rule, is_on)
            report.append(f"alert {rule}: {'raised' if is_on else 'cleared'}")
        with self._begin() as connection:
            self._remember(connection, "heartbeat", False)
        return report

    @staticmethod
    def _remember(connection: Connection, rule: str, firing: bool) -> None:
        connection.execute(text(
            "INSERT INTO alert_state (rule, firing) VALUES (:r, :f)"
            " ON CONFLICT (rule) DO UPDATE SET firing = :f, at = now()"), {"r": rule, "f": firing})
