"""Upstream, freeze, ordering and overlap from the Phase 1 graph (SPEC-009-R5, R7).

How a window is read: a release's *current* window, `Release.window`, a (first day, last day) pair
of dates. Two windows overlap when they share a day. A needed release ships *after* the target when
its first day is later than the target's last day, which is the wrong order.
"""
# covers: SPEC-009-R5, SPEC-009-R7

from __future__ import annotations

from datetime import date

from thalam_checker import conflicts
from thalam_shared.graph import Component, Graph, Need, Release, Window, make_graph


def _day(n: int) -> tuple[date, date]:
    return (date(2026, 12, n), date(2026, 12, n))


def _graph(releases: list[Release], windows: list[Window] | None = None) -> Graph:
    comps = [Component("web", "team-a"), Component("ledger", "team-b"), Component("other", "t")]
    return make_graph(comps, [("web", "ledger")], releases, windows or [])


def _web(day: int = 10, needs: tuple[Need, ...] = (Need("ledger", ">=2.0.0"),)) -> Release:
    return Release("web", "1.0.0", "ready", _day(day), needs)


def test_prod_already_meets_the_need_so_nothing_is_upstream_and_nothing_conflicts() -> None:
    g = _graph([Release("ledger", "2.0.0", "released", _day(1)), _web()])
    got = conflicts.graph_facts(g, "web", "1.0.0")
    assert got == conflicts.GraphFacts((), False, _day(10), (), ())


def test_a_needed_release_still_in_flight_is_upstream_and_ships_first_when_earlier() -> None:
    g = _graph([Release("ledger", "2.0.0", "ready", _day(5)), _web(10)])
    got = conflicts.graph_facts(g, "web", "1.0.0")
    assert got.upstream_unreleased == ("ledger 2.0.0",)
    assert got.must_go_first == ()  # it ships first, as it should
    assert got.overlaps == ()


def test_a_needed_release_planned_after_the_target_is_the_wrong_order() -> None:
    g = _graph([Release("ledger", "2.0.0", "ready", _day(12)), _web(10)])
    got = conflicts.graph_facts(g, "web", "1.0.0")
    assert got.must_go_first == ("ledger 2.0.0",)
    assert got.upstream_unreleased == ("ledger 2.0.0",)


def test_windows_that_share_a_day_overlap_but_are_not_the_wrong_order() -> None:
    g = _graph([Release("ledger", "2.0.0", "ready", _day(10)), _web(10)])
    got = conflicts.graph_facts(g, "web", "1.0.0")
    assert got.overlaps == ("ledger 2.0.0",)
    assert got.must_go_first == ()


def test_an_unrelated_in_flight_release_of_a_needed_component_still_overlaps() -> None:
    g = _graph([Release("ledger", "2.0.0", "released", _day(1)),
                Release("ledger", "2.1.0", "planned", _day(10)), _web(10)])
    got = conflicts.graph_facts(g, "web", "1.0.0")
    assert got.upstream_unreleased == ()  # prod meets the need
    assert got.overlaps == ("ledger 2.1.0",)


def test_a_release_of_a_component_it_does_not_need_never_conflicts() -> None:
    g = _graph([Release("ledger", "2.0.0", "released", _day(1)),
                Release("other", "1.0.0", "ready", _day(10)), _web(10)])
    assert conflicts.graph_facts(g, "web", "1.0.0").overlaps == ()


def test_a_need_nothing_can_meet_is_upstream_not_released() -> None:
    g = _graph([_web(10, needs=(Need("ledger", ">=9.0.0"),))])
    assert conflicts.graph_facts(g, "web", "1.0.0").upstream_unreleased == ("ledger",)


def test_a_window_touching_a_freeze_is_frozen() -> None:
    g = _graph([_web(10)], [Window("year-end", "freeze", date(2026, 12, 9), date(2026, 12, 11))])
    assert conflicts.graph_facts(g, "web", "1.0.0").frozen is True


def test_a_release_the_graph_does_not_know_is_unknown_everywhere() -> None:
    g = _graph([_web()])
    assert conflicts.graph_facts(g, "web", "9.9.9") == conflicts.GraphFacts(None, None, None,
                                                                          None, None)
    assert conflicts.graph_facts(g, "nope", "1.0.0").frozen is None


def test_a_release_with_no_needs_has_nothing_upstream() -> None:
    g = _graph([Release("web", "1.0.0", "ready", _day(10))])
    got = conflicts.graph_facts(g, "web", "1.0.0")
    assert (got.upstream_unreleased, got.must_go_first, got.overlaps) == ((), (), ())
