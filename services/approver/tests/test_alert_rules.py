# covers: SPEC-019-R2
from __future__ import annotations

import pytest
from approver_world import World
from sqlalchemy import text
from thalam_approver.alerts import Lines, Window, fires, lines_from_settings, read_window
from thalam_shared.env import MissingSetting

LINES = Lines()


def audit(desk: World, outcome: str, verdict: str, *, ms: int | None = 1000, minutes: int = 1,
          lookup: str = "none") -> None:
    desk.as_role(None)
    desk.db.execute(text(
        "INSERT INTO audit_event (at, actor, thread, question, lookup, component, version,"
        " outcome, verdict, model, ms) VALUES (now() - make_interval(mins => :m), 'u', 't', 'q',"
        " :lookup, '', '', :o, :v, 'm', :ms)"),
        {"m": minutes, "lookup": lookup, "o": outcome, "v": verdict, "ms": ms})


def test_each_rule_fires_only_above_its_line_and_with_enough_turns() -> None:
    # failure: 2 of 10 is exactly the line (20 %), not above it
    assert "failure" not in fires(Window(turns=10, failed=2), LINES)
    assert "failure" in fires(Window(turns=10, failed=3), LINES)
    # and four failed turns of four are too few to say anything: one bad hour never pages
    assert fires(Window(turns=4, failed=4), LINES) == {}
    assert "failure" in fires(Window(turns=5, failed=5), LINES)
    # refusals: 5 of 10 is the line; 6 is above
    assert "refusals" not in fires(Window(turns=10, refused=5), LINES)
    assert "refusals" in fires(Window(turns=10, refused=6), LINES)
    # dropped is judged over the turns that had a summary, not over all turns
    assert fires(Window(turns=20, summaries=4, dropped=4), LINES) == {}
    assert "dropped" in fires(Window(turns=20, summaries=6, dropped=4), LINES)
    assert "dropped" not in fires(Window(turns=20, summaries=6, dropped=3), LINES)
    # slow: the 95th percentile, in seconds, over timed turns
    assert "slow" not in fires(Window(turns=9, timed=9, p95_ms=90_000), LINES)
    assert "slow" in fires(Window(turns=9, timed=9, p95_ms=90_001), LINES)
    assert fires(Window(turns=3, timed=3, p95_ms=500_000), LINES) == {}
    # the numbers are in the words
    found = fires(Window(turns=10, failed=4), LINES)["failure"]
    assert "4 of 10" in found and "40%" in found and "line 20%" in found


def test_a_rule_can_be_turned_off_by_moving_its_line() -> None:
    off = Lines(failure=100, refusals=100, dropped=100, slow_seconds=10_000_000)
    assert fires(Window(turns=10, failed=10, refused=10, summaries=10, dropped=10, timed=10,
                        p95_ms=9e6), off) == {}


def test_the_lines_are_settings_with_checked_values() -> None:
    def none(name: str) -> str:
        raise MissingSetting(name)

    assert lines_from_settings(none) == LINES
    given = {"ALERT_REFUSAL_PERCENT": "30", "ALERT_SLOW_SECONDS": "45"}

    def read(name: str) -> str:
        if name not in given:
            raise MissingSetting(name)
        return given[name]

    assert (lines_from_settings(read).refusals, lines_from_settings(read).slow_seconds) == (30, 45)
    for bad in (dict(failure=120), dict(slow_seconds=0), dict(window=0), dict(min_turns=0)):
        with pytest.raises(ValueError):
            Lines(**bad)


def test_the_window_counts_finished_turns_only(desk: World) -> None:
    audit(desk, "answered", "-")  # the facts row of an answered turn: not a turn yet
    audit(desk, "answered", "kept", ms=2000)
    audit(desk, "answered", "dropped: unknown name", ms=4000)
    audit(desk, "unavailable", "model unavailable", ms=500)
    audit(desk, "refused", "blocked: injection", ms=50)
    audit(desk, "refused", "paused: waiting for a decision", ms=10)  # not the screen
    audit(desk, "refused", "no", lookup="approval_click", ms=None)  # a Slack click, not a chat turn
    audit(desk, "refused", "purged: x", lookup="retention", ms=None)
    audit(desk, "answered", "kept", minutes=40, ms=1000)  # outside the 15 minutes
    w = read_window(desk.as_role("thalam_approver").connection(), 15)
    assert (w.turns, w.failed, w.refused, w.summaries, w.dropped, w.timed) == (5, 1, 1, 2, 1, 5)
    assert 3000 < w.p95_ms <= 4000
