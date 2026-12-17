"""The feed is valid RFC 5545 and cannot be injected through a name (SPEC-010-R12)."""
# covers: SPEC-010-R12

from __future__ import annotations

from datetime import UTC, date, datetime

from thalam_shared.graph import Component, Release, Window, make_graph
from thalam_shared.ical import escape, events, fold, render

NOW = datetime(2026, 12, 17, 18, 30, 5, tzinfo=UTC)


def _graph(*, extra_window: str = "year-end freeze"):  # type: ignore[no-untyped-def]
    return make_graph(
        [Component("payments-gw", "pay"), Component("ledger-svc", "led")], [],
        [Release("payments-gw", "3.2.1", "planned", (date(2026, 12, 15), date(2026, 12, 15))),
         Release("ledger-svc", "1.0.0", "released", (date(2026, 12, 1), date(2026, 12, 1)))],
        [Window(extra_window, "freeze", date(2026, 12, 19), date(2027, 1, 4))])


def test_the_feed_is_a_calendar_with_crlf_and_a_final_break() -> None:
    text = render(events(_graph()), NOW)
    assert text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")
    assert text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in text.replace("\r\n", "")


def test_one_event_per_release_in_flight_and_per_window_and_not_for_a_released_one() -> None:
    text = render(events(_graph()), NOW)
    assert text.count("BEGIN:VEVENT") == 2 == text.count("END:VEVENT")
    assert "Release payments-gw 3.2.1 (planned)" in text
    assert "ledger-svc" not in text
    assert "Freeze: year-end freeze" in text


def test_dates_are_all_day_and_the_end_is_the_day_after() -> None:
    text = render(events(_graph()), NOW)
    assert "DTSTART;VALUE=DATE:20261215\r\nDTEND;VALUE=DATE:20261216\r\n" in text
    assert "DTSTART;VALUE=DATE:20261219\r\nDTEND;VALUE=DATE:20270105\r\n" in text
    assert "DTSTAMP:20261217T183005Z\r\n" in text


def test_uids_are_stable_between_runs_and_unique() -> None:
    first = [e.uid for e in events(_graph())]
    again = [e.uid for e in events(_graph())]
    assert first == again and len(set(first)) == len(first)
    assert "release-payments-gw-3.2.1@thalam.invalid" in first


def test_special_characters_are_escaped() -> None:
    assert escape("a, b; c\\d") == "a\\, b\\; c\\\\d"
    assert escape("one\ntwo\r\nthree") == "one\\ntwo\\nthree"


def test_a_name_cannot_start_a_second_event_or_property() -> None:
    hostile = "x\r\nBEGIN:VEVENT\r\nUID:evil@x\r\nEND:VEVENT"
    text = render(events(_graph(extra_window=hostile)), NOW)
    lines = text.split("\r\n")
    assert sum(1 for line in lines if line == "BEGIN:VEVENT") == 2
    assert not any(line.startswith("UID:evil") for line in lines)
    assert any(line.startswith("SUMMARY:Freeze: x\\nBEGIN:VEVENT") for line in lines)


def test_long_lines_are_folded_at_75_octets_never_inside_a_character() -> None:
    long = "é" * 100  # two octets each
    for line in fold("SUMMARY:" + long):
        assert len(line.encode("utf-8")) <= 75
    text = "\r\n".join(fold("SUMMARY:" + long))
    assert text.replace("\r\n ", "") == "SUMMARY:" + long
    assert all(line.startswith(" ") for line in fold("SUMMARY:" + long)[1:])


def test_events_are_in_date_order() -> None:
    firsts = [e.first for e in events(_graph())]
    assert firsts == sorted(firsts)
