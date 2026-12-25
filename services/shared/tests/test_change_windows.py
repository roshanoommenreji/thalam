# covers: SPEC-023-R5
"""ServiceNow change windows in the calendar feed, and the gaps in the digest (SPEC-023-R5)."""

from __future__ import annotations

from datetime import UTC, date, datetime

from thalam_shared import digest
from thalam_shared.graph import Component, Release, Window, make_graph
from thalam_shared.ical import ChangeWindow, change_events, events, render

NOW = datetime(2026, 12, 17, 18, 30, 5, tzinfo=UTC)
GRAPH = make_graph(
    [Component("payments-gw", "pay"), Component("ledger-svc", "led"),
     Component("cart-api", "shop")],
    [],
    [Release("payments-gw", "3.2.1", "planned", (date(2026, 12, 15), date(2026, 12, 15))),
     Release("ledger-svc", "1.0.0", "scoped", (date(2026, 12, 16), date(2026, 12, 16))),
     Release("cart-api", "2.3.0", "ready", (date(2026, 12, 17), date(2026, 12, 17)))],
    [Window("year-end freeze", "freeze", date(2026, 12, 19), date(2027, 1, 4))])
CHANGES = {
    "payments-gw 3.2.1": ChangeWindow("CHG0030001", "2026-12-15 09:00:00", "2026-12-15 11:00:00"),
    "ledger-svc 1.0.0": None,  # no change request, or no window on it
    # a number a person typed with a line break and a property name in it: refused, not written
    "cart-api 2.3.0": ChangeWindow("CHG1\r\nATTENDEE:x", "2026-12-17 09:00:00",
                                   "2026-12-17 10:00:00"),
}


def test_change_windows_appear_in_the_feed_and_gaps_in_the_digest() -> None:
    found, gaps = change_events(GRAPH, CHANGES)
    assert [e.category for e in found] == ["CHANGE"]
    text = render(events(GRAPH, found), NOW)
    assert "SUMMARY:Change CHG0030001 for payments-gw 3.2.1\\, 09:00 to 11:00" in text
    assert "CATEGORIES:CHANGE" in text
    assert "DTSTART;VALUE=DATE:20261215" in text
    assert "ATTENDEE" not in text
    assert gaps == ["cart-api 2.3.0", "ledger-svc 1.0.0"]
    lines = digest.week(GRAPH, date(2026, 12, 14), gaps)
    assert any(line == "No change window found for: cart-api 2.3.0, ledger-svc 1.0.0"
               for line in lines)


def test_the_freeze_and_release_events_are_unchanged() -> None:
    found, _ = change_events(GRAPH, CHANGES)
    before = [e for e in events(GRAPH)]
    after = [e for e in events(GRAPH, found) if e.category != "CHANGE"]
    assert before == after
    assert digest.week(GRAPH, date(2026, 12, 14)) == digest.week(GRAPH, date(2026, 12, 14), [])


def test_a_window_that_ends_before_it_starts_or_does_not_parse_is_a_gap() -> None:
    odd = {"payments-gw 3.2.1": ChangeWindow("CHG0030001", "2026-12-15 11:00:00",
                                              "2026-12-15 09:00:00"),
           "ledger-svc 1.0.0": ChangeWindow("CHG0030002", "tomorrow", "later"),
           "cart-api 2.3.0": ChangeWindow("CHG0030003", "2026-12-17 09:00:00",
                                           "2026-12-17 10:00:00")}
    found, gaps = change_events(GRAPH, odd)
    assert [e.summary.split(" for ")[0] for e in found] == ["Change CHG0030003"]
    assert gaps == ["ledger-svc 1.0.0", "payments-gw 3.2.1"]


def test_uids_are_stable_so_a_calendar_updates_instead_of_adding() -> None:
    first = [e.uid for e in change_events(GRAPH, CHANGES)[0]]
    again = [e.uid for e in change_events(GRAPH, CHANGES)[0]]
    assert first == again and all(u.endswith("@thalam.invalid") for u in first)
