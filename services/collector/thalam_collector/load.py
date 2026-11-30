"""Records -> Postgres, in the caller's one transaction, as thalam_loader (SPEC-002-R4, R6, R7).

Two kinds of table (thalam_shared.models):
- mirrors (component, dependency, release_item, calendar_window) are made to match the files; a
  component that leaves the catalog is retired, never deleted;
- written once (release, release_need, release_event) only gain rows. If the database holds a
  release, need, Jira version or event the files no longer do, the load raises LoadError before
  writing anything: history is written once.

The caller opens the transaction and commits it. Nothing here commits, and every check runs before
the first write, so a LoadError leaves the database as it was. K2 (the loader's grants) is why the
code never UPDATEs or DELETEs a written-once row, and never UPDATEs a component's name.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session
from thalam_shared import models
from thalam_shared.lifecycle import Event

from thalam_collector.company import Company
from thalam_collector.problems import LoadError, Problem
from thalam_collector.text import flatten

TABLES: dict[str, type[models.Base]] = {
    "component": models.Component, "dependency": models.Dependency,
    "release": models.Release, "release_need": models.ReleaseNeed,
    "release_event": models.ReleaseEvent, "release_item": models.ReleaseItem,
    "calendar_window": models.CalendarWindow,
}
DESCRIPTION_CAP = 1_000  # K1: component.description
SUMMARY_CAP = 255  # K1: release_item.summary
STATUS_CAP = 64  # K6


@dataclass(frozen=True)
class Report:
    """What a load did. It holds counts and names only, never free text from a file."""

    added: dict[str, int]  # rows added per table, in TABLES order; empty when nothing was new
    retired: tuple[str, ...]
    warnings: tuple[str, ...]


def _key(event: Event) -> tuple[Any, ...]:
    return (event.kind, event.state, event.window, event.at)


def _existing_releases(session: Session) -> dict[tuple[str, str], models.Release]:
    rows = session.execute(
        select(models.Release, models.Component.name)
        .join(models.Component, models.Release.component_id == models.Component.id))
    # A Row unpacks like a tuple; Result.tuples() is deprecated since SQLAlchemy 2.1.
    return {(name, release.version): release for release, name in rows}


def _history_problems(session: Session, company: Company) -> list[Problem]:
    """Everything the database holds that the files no longer say, one problem per release."""
    files = {(r.component, r.version): r for r in company.releases}
    names = {c.id: c.name for c in session.scalars(select(models.Component))}
    needs: dict[int, set[tuple[str, str]]] = {}
    for n in session.scalars(select(models.ReleaseNeed)):
        needs.setdefault(n.release_id, set()).add((names[n.component_id], n.spec))
    events: dict[int, set[tuple[Any, ...]]] = {}
    for e in session.scalars(select(models.ReleaseEvent)):
        events.setdefault(e.release_id, set()).add(_key(e.as_event()))
    problems: list[Problem] = []
    for (component, version), row in sorted(_existing_releases(session).items()):
        label = f"{component} {version}"  # a name and X.Y.Z, both checked patterns
        record = files.get((component, version))
        if record is None:
            problems.append(Problem("releases/", label, "the database holds this release but the "
                                    "files no longer do; history is written once"))
            continue
        if needs.get(row.id, set()) != set(record.needs):
            problems.append(Problem(record.file, label, "its needs differ from the ones already "
                                    "loaded; a release's needs are written once"))
        if row.jira_version_id != record.jira_version_id:
            problems.append(Problem(record.file, label, "its Jira version differs from the one "
                                    "already loaded; it is written once"))
        missing = events.get(row.id, set()) - {_key(e) for e in record.events}
        if missing:
            problems.append(Problem(record.file, label, f"{len(missing)} event(s) in the database "
                                    "are missing from the files; history is written once"))
    return problems


def load(session: Session, company: Company, *, now: datetime) -> Report:
    # One load at a time: the history check below must see what the last load wrote. The lock is
    # released with the transaction.
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('thalam.load'))"))
    problems = _history_problems(session, company)
    if problems:
        raise LoadError(problems)
    added: Counter[str] = Counter()

    # Components: a mirror; one that leaves the catalog is retired, never deleted or renamed.
    rows = {c.name: c for c in session.scalars(select(models.Component))}
    wanted = {c.name: c for c in company.catalog.components}
    for name, c in wanted.items():
        description = flatten(c.description, DESCRIPTION_CAP)
        row = rows.get(name)
        if row is None:
            row = models.Component(name=name, owner=c.owner, type=c.type, lifecycle=c.lifecycle,
                                   description=description)
            session.add(row)
            rows[name] = row
            added["component"] += 1
        else:
            row.owner, row.type, row.lifecycle = c.owner, c.type, c.lifecycle
            row.description, row.retired_at = description, None
    retired = []
    for name, row in sorted(rows.items()):
        if name not in wanted and row.retired_at is None:
            row.retired_at = now
            retired.append(name)
    session.flush()
    ids = {name: row.id for name, row in rows.items()}

    # Dependencies: a mirror; the edge set is replaced.
    want_edges = {(ids[c.name], ids[d]) for c in company.catalog.components for d in c.depends_on}
    have_edges = {(src, dst) for src, dst in session.execute(
        select(models.Dependency.src_id, models.Dependency.dst_id))}
    for src, dst in sorted(have_edges - want_edges):
        session.execute(delete(models.Dependency).where(models.Dependency.src_id == src,
                                                        models.Dependency.dst_id == dst))
    for src, dst in sorted(want_edges - have_edges):
        session.add(models.Dependency(src_id=src, dst_id=dst))
        added["dependency"] += 1

    # Releases, needs, events: written once, so only additions.
    have = _existing_releases(session)
    have_events = {(e.release_id, _key(e.as_event()))
                   for e in session.scalars(select(models.ReleaseEvent))}
    release_ids: dict[tuple[str, str], int] = {}
    for record in company.releases:
        release = have.get((record.component, record.version))
        if release is None:
            release = models.Release(component_id=ids[record.component], version=record.version,
                                     jira_version_id=record.jira_version_id)
            session.add(release)
            session.flush()
            added["release"] += 1
            for component, spec in record.needs:
                session.add(models.ReleaseNeed(release_id=release.id,
                                               component_id=ids[component], spec=spec))
                added["release_need"] += 1
        release_ids[(record.component, record.version)] = release.id
        for event in record.events:
            if (release.id, _key(event)) not in have_events:
                session.add(models.ReleaseEvent.from_event(release.id, event))
                added["release_event"] += 1

    # Release items: a mirror of the Jira files.
    items = {(i.release_id, i.jira_key): i for i in session.scalars(select(models.ReleaseItem))}
    wanted_items = set()
    for item in company.items:
        key = (release_ids[(item.component, item.version)], item.jira_key)
        wanted_items.add(key)
        summary = flatten(item.summary, SUMMARY_CAP)
        status = flatten(item.status, STATUS_CAP)
        existing = items.get(key)
        if existing is None:
            session.add(models.ReleaseItem(release_id=key[0], jira_key=item.jira_key,
                                           summary=summary, status=status))
            added["release_item"] += 1
        else:
            existing.summary, existing.status = summary, status
    for key, existing in items.items():
        if key not in wanted_items:
            session.delete(existing)

    # Calendar windows: a mirror of calendar.yaml.
    windows = {w.name: w for w in session.scalars(select(models.CalendarWindow))}
    for w in company.windows:
        window = windows.get(w.name)
        if window is None:
            session.add(models.CalendarWindow(name=w.name, kind=w.kind, starts=w.starts,
                                              ends=w.ends))
            added["calendar_window"] += 1
        else:
            window.kind, window.starts, window.ends = w.kind, w.starts, w.ends
    kept = {w.name for w in company.windows}
    for name, window in windows.items():
        if name not in kept:
            session.delete(window)

    session.flush()
    in_order = {t: added[t] for t in TABLES if added[t]}
    return Report(in_order, tuple(retired), company.warnings)
