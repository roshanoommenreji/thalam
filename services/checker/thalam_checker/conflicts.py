"""What the release graph says about one release: upstream, freeze, order, overlap (SPEC-009).

Everything here is the Phase 1 graph, already loaded. No SQL is added and no number is invented: if
the graph does not know the release, or cannot order it (a loop), the answers are `None`, which the
checks read as `unknown`.

A window is a release's current (first day, last day). Two windows overlap when they share a day. A
needed release is in the wrong order when it is planned to start after the target's last day.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from thalam_shared.graph import Graph, GraphError, UnknownName, in_freeze, must_ship_before, release


@dataclass(frozen=True)
class GraphFacts:
    upstream_unreleased: tuple[str, ...] | None  # labels the release still waits for
    frozen: bool | None
    planned: tuple[date, date] | None
    must_go_first: tuple[str, ...] | None  # needed releases planned AFTER the target
    overlaps: tuple[str, ...] | None  # in-flight releases of a needed component, same days


def _shares_a_day(a: tuple[date, date], b: tuple[date, date]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def graph_facts(g: Graph, component: str, version: str) -> GraphFacts:
    try:
        target = release(g, component, version)
    except (UnknownName, ValueError):
        return GraphFacts(None, None, None, None, None)
    frozen = in_freeze(g, target)
    needed = {need.component for need in target.needs}
    overlaps = tuple(sorted(
        r.label for r in g.releases
        if r.component in needed and r.in_flight and r.label != target.label
        and _shares_a_day(r.window, target.window)))
    try:
        answer = must_ship_before(g, component, version)
    except GraphError:
        return GraphFacts(None, frozen, target.window, None, overlaps)
    waiting = [step.release for step in answer.steps]
    upstream = tuple(r.label for r in waiting) + tuple(b.need.component for b in answer.blockers)
    after = tuple(r.label for r in waiting if r.window[0] > target.window[1])
    return GraphFacts(upstream, frozen, target.window, after, overlaps)
