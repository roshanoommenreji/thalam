"""The weekly digest: what is going out this week, and what is in the way (SPEC-010-R13).

Pure text from the release graph and a start day. Releases are listed by day, freezes and blackouts
that touch the week come next, and any release in flight whose window touches one is flagged as a
conflict, whether or not it falls in this week, because the person reading it wants to know before
the day. Names are the graph's own and never carry a Jira summary or any free text.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

from thalam_shared.graph import Graph, in_freeze

DAYS = 7


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _touches(first: date, last: date, a: date, b: date) -> bool:
    return first <= b and last >= a


def week(g: Graph, start: date, no_window: Sequence[str] = ()) -> list[str]:
    end = start + timedelta(days=DAYS - 1)
    flying = [r for r in g.releases if r.in_flight]
    out = [f"Release calendar, {start} to {end}"]
    listed = False
    for offset in range(DAYS):
        day = start + timedelta(days=offset)
        names = [f"{r.label} ({r.state})" for r in flying if r.window[0] <= day <= r.window[1]]
        if names:
            out.append(f"{day:%a} {day}: " + "; ".join(names))
            listed = True
    if not listed:
        out.append("Nothing planned this week.")
    around = [w for w in g.windows if _touches(w.starts, w.ends, start, end)]
    for w in around:
        out.append(f"{w.kind.capitalize()}: {w.name}, {w.starts} to {w.ends}")
    for r in flying:
        if in_freeze(g, r):
            hit = ", ".join(w.name for w in g.windows
                            if _touches(w.starts, w.ends, r.window[0], r.window[1]))
            out.append(f"Conflict: {r.label}, {r.window[0]} to {r.window[1]}, touches {hit}")
    if no_window:
        out.append("No change window found for: " + ", ".join(no_window))
    return out
