"""The release life cycle, pinned as it behaves today (K4, `thalam_shared.lifecycle`).

Characterisation tests: they describe what `allowed()` and `current()` do now, move by move, so a
change to the one table that the schema's CHECKs, the collector and the graph queries all lean on
fails here by name. No database is needed. The expected moves below are written out by hand from
K4's text, not derived from the module's own tables, so a typo in the module cannot agree with
itself.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from itertools import product
from pathlib import Path

import pytest
from thalam_shared import lifecycle
from thalam_shared.lifecycle import NOT_IN_FLIGHT, STATES, Event, allowed, current

ROOT = Path(__file__).resolve().parents[3]

NINE = ("planned", "scoped", "ready", "change_approved", "deploying", "verifying", "released",
        "rolled_back", "cancelled")

# Every move K4 allows, and nothing else: 14 of the 90 (previous, new) pairs.
ALLOWED_MOVES = frozenset({
    (None, "planned"),
    # forward, one step at a time
    ("planned", "scoped"), ("scoped", "ready"), ("ready", "change_approved"),
    ("change_approved", "deploying"), ("deploying", "verifying"), ("verifying", "released"),
    # cancelled follows planned, scoped, ready or change_approved
    ("planned", "cancelled"), ("scoped", "cancelled"), ("ready", "cancelled"),
    ("change_approved", "cancelled"),
    # rolled_back follows deploying, verifying or released
    ("deploying", "rolled_back"), ("verifying", "rolled_back"), ("released", "rolled_back"),
})
PAIRS = list(product((None, *NINE), NINE))

START = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
FIRST = (date(2026, 12, 1), date(2026, 12, 3))
MOVED = (date(2026, 12, 8), date(2026, 12, 9))


def _pair_id(pair: tuple[str | None, str]) -> str:
    previous, new = pair
    return f"{previous}->{new}"


def _at(hours: int) -> datetime:
    return START + timedelta(hours=hours)


def test_the_nine_states_and_the_in_flight_set() -> None:
    assert STATES == NINE
    assert NOT_IN_FLIGHT == frozenset({"released", "rolled_back", "cancelled"})
    assert isinstance(NOT_IN_FLIGHT, frozenset)


def test_the_pairs_cover_every_state_and_none() -> None:
    # Guards the guard: 10 previous states (None and the nine) times 9 new states.
    assert len(PAIRS) == 90
    assert len(ALLOWED_MOVES) == 14


@pytest.mark.parametrize("pair", PAIRS, ids=_pair_id)
def test_allowed_moves_for_every_pair_of_states(pair: tuple[str | None, str]) -> None:
    previous, new = pair
    assert allowed(previous, new) is (pair in ALLOWED_MOVES), pair


def test_staying_in_the_same_state_is_never_allowed() -> None:
    assert not any(allowed(state, state) for state in NINE)


def test_a_first_event_can_only_be_planned() -> None:
    assert [state for state in NINE if allowed(None, state)] == ["planned"]


def test_nothing_follows_cancelled_and_only_rolled_back_follows_released() -> None:
    assert [state for state in NINE if allowed("cancelled", state)] == []
    assert [state for state in NINE if allowed("rolled_back", state)] == []
    assert [state for state in NINE if allowed("released", state)] == ["rolled_back"]


def test_an_unknown_state_is_refused_not_raised() -> None:
    assert allowed(None, "bogus") is False
    assert allowed("bogus", "planned") is False
    assert allowed("planned", "bogus") is False
    assert allowed("bogus", "cancelled") is False
    assert allowed("bogus", "rolled_back") is False


def test_the_migration_lists_the_same_nine_states() -> None:
    """K1 rule 3: the names live twice, because a migration must not import app code. The database
    test compares the CHECK in Postgres; this offline copy compares the migration's source."""
    source = (ROOT / "migrations" / "versions" / "0001_release_graph.py").read_text("utf-8")
    block = re.search(r"^STATES = \((.*?)\)$", source, re.DOTALL | re.MULTILINE)
    assert block, "STATES is no longer a tuple in migration 0001"
    assert tuple(re.findall(r"'(\w+)'", block.group(1))) == STATES


# ---- current() ---------------------------------------------------------------------------------


def _planned(at: datetime, window: tuple[date, date] = FIRST) -> Event:
    return Event(kind="state", at=at, state="planned", window=window)


def _state(at: datetime, state: str) -> Event:
    return Event(kind="state", at=at, state=state)


def _replan(at: datetime, window: tuple[date, date]) -> Event:
    return Event(kind="replan", at=at, window=window)


def test_current_takes_the_latest_state_and_window() -> None:
    events = [_planned(_at(0)), _state(_at(1), "scoped"), _state(_at(2), "ready")]
    assert current(events) == ("ready", FIRST)


def test_current_takes_the_latest_state_and_window_in_any_order() -> None:
    events = [_planned(_at(0)), _state(_at(1), "scoped"), _replan(_at(2), MOVED),
              _state(_at(3), "ready")]
    expected = ("ready", MOVED)
    for ordering in ([0, 1, 2, 3], [3, 2, 1, 0], [2, 0, 3, 1], [1, 3, 0, 2]):
        assert current([events[i] for i in ordering]) == expected, ordering


def test_a_replan_moves_the_window_but_not_the_state() -> None:
    events = [_planned(_at(0)), _state(_at(1), "scoped"), _replan(_at(2), MOVED)]
    assert current(events) == ("scoped", MOVED)


def test_a_replan_before_the_planned_event_is_overtaken_by_it() -> None:
    # Order is by `at`, not by kind: the later planned event's window wins.
    events = [_replan(_at(0), MOVED), _planned(_at(1), FIRST)]
    assert current(events) == ("planned", FIRST)


def test_a_state_event_without_a_window_keeps_the_earlier_window() -> None:
    assert current([_planned(_at(0)), _state(_at(5), "cancelled")]) == ("cancelled", FIRST)


def test_current_accepts_any_iterable() -> None:
    def generate() -> Iterator[Event]:
        yield _state(_at(1), "scoped")
        yield _planned(_at(0))

    assert current(generate()) == ("scoped", FIRST)
    assert current(iter((_planned(_at(0)),))) == ("planned", FIRST)
    assert current(tuple([_planned(_at(0))])) == ("planned", FIRST)


def test_current_without_any_event_raises() -> None:
    with pytest.raises(ValueError, match="planned event with its window"):
        current([])


def test_current_without_a_planned_event_raises() -> None:
    # A replan alone gives a window but no state.
    with pytest.raises(ValueError, match="planned event with its window"):
        current([_replan(_at(0), MOVED)])


def test_current_without_a_window_raises() -> None:
    # A state with no window anywhere: the window comes only from planned and replan events.
    with pytest.raises(ValueError, match="planned event with its window"):
        current([_state(_at(0), "scoped")])


def test_the_module_exposes_the_k4_names() -> None:
    for name in ("STATES", "NOT_IN_FLIGHT", "allowed", "Event", "current"):
        assert hasattr(lifecycle, name), name
    event = Event(kind="state", at=START)
    assert (event.state, event.window) == (None, None)
    with pytest.raises(AttributeError):  # frozen dataclass
        event.state = "planned"  # type: ignore[misc]
