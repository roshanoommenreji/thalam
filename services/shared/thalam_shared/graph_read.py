"""Postgres -> Graph (SPEC-002-R8): the tables a Graph is made of, read in the caller's one
transaction.

The caller picks the role and the isolation level, and owns the transaction: load_graph never
commits, rolls back or closes it. `make ask` opens a REPEATABLE READ transaction as thalam_reader,
so every table is read from one snapshot and a load running at the same moment cannot show it half
a graph. Under READ COMMITTED each statement sees its own snapshot, so a caller that wants a
consistent graph must not use it.

Free text is never fetched (CLAUDE.md rule 4): component.description and release_item.summary have
nowhere to go in a Graph, so no statement here names them, and release_item is not read at all.
Nothing here builds a Graph by hand: make_graph canonicalises it and refuses a malformed one, the
same as for the fixture files (thalam_collector.company.to_graph), and thalam_shared.lifecycle
decides each release's current state and window.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from thalam_shared import graph, models
from thalam_shared.lifecycle import Event, current


def load_graph(session: Session) -> graph.Graph:
    components = session.execute(select(
        models.Component.id, models.Component.name, models.Component.owner,
        models.Component.retired_at)).all()
    names = {c.id: c.name for c in components}
    edges = [(names[src], names[dst]) for src, dst in session.execute(
        select(models.Dependency.src_id, models.Dependency.dst_id))]

    needs: dict[int, list[graph.Need]] = {}
    for need in session.scalars(select(models.ReleaseNeed)):
        needs.setdefault(need.release_id, []).append(
            graph.Need(names[need.component_id], need.spec))
    events: dict[int, list[Event]] = {}
    for row in session.scalars(select(models.ReleaseEvent)):
        events.setdefault(row.release_id, []).append(row.as_event())
    releases = []
    for release in session.scalars(select(models.Release)):
        state, window = current(events.get(release.id, []))
        releases.append(graph.Release(names[release.component_id], release.version, state, window,
                                      tuple(needs.get(release.id, []))))

    windows = [graph.Window(w.name, w.kind, w.starts, w.ends)
               for w in session.scalars(select(models.CalendarWindow))]
    return graph.make_graph(
        [graph.Component(c.name, c.owner, c.retired_at is not None) for c in components],
        edges, releases, windows)
