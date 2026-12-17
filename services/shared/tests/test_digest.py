"""The weekly digest (SPEC-010-R13)."""
# covers: SPEC-010-R13

from __future__ import annotations

from datetime import date

from thalam_shared.digest import week
from thalam_shared.graph import Component, Release, Window, make_graph

COMPONENTS = [Component("payments-gw", "pay"), Component("ledger-svc", "led")]
FREEZE = Window("year-end freeze", "freeze", date(2026, 12, 19), date(2027, 1, 4))


def _g(*releases: Release, windows: tuple[Window, ...] = (FREEZE,)):  # type: ignore[no-untyped-def]
    return make_graph(COMPONENTS, [], releases, windows)


def test_releases_are_listed_by_day_inside_the_week() -> None:
    g = _g(Release("payments-gw", "3.2.1", "planned", (date(2026, 12, 15), date(2026, 12, 16))))
    out = week(g, date(2026, 12, 14))
    assert out[0] == "Release calendar, 2026-12-14 to 2026-12-20"
    assert "Tue 2026-12-15: payments-gw 3.2.1 (planned)" in out
    assert "Wed 2026-12-16: payments-gw 3.2.1 (planned)" in out
    assert not any(line.startswith("Mon") for line in out)


def test_a_freeze_that_touches_the_week_is_listed() -> None:
    out = week(_g(), date(2026, 12, 14))
    assert "Freeze: year-end freeze, 2026-12-19 to 2027-01-04" in out
    assert "Nothing planned this week." in out


def test_a_week_the_freeze_does_not_touch_does_not_list_it() -> None:
    assert not any("Freeze" in line for line in week(_g(), date(2026, 12, 1)))


def test_a_release_inside_a_freeze_is_flagged_even_if_not_this_week() -> None:
    g = _g(Release("payments-gw", "3.4.0", "planned", (date(2026, 12, 22), date(2026, 12, 22))))
    out = week(g, date(2026, 12, 14))
    assert "Conflict: payments-gw 3.4.0, 2026-12-22 to 2026-12-22, touches year-end freeze" in out


def test_a_released_release_is_not_listed_or_flagged() -> None:
    g = _g(Release("payments-gw", "3.0.0", "released", (date(2026, 12, 20), date(2026, 12, 20))))
    out = week(g, date(2026, 12, 14))
    assert out[-2:] == ["Nothing planned this week.",
                        "Freeze: year-end freeze, 2026-12-19 to 2027-01-04"]
