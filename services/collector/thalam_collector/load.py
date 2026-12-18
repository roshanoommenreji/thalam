"""Records -> Postgres, in the caller's one transaction, as thalam_loader (SPEC-002-R4, R6, R7).

Two kinds of table (thalam_shared.models):
- mirrors (component, dependency, release_item, calendar_window) are made to match the files; a
  component that leaves the catalog is retired, never deleted, and keeps its releases;
- written once (release, release_need, release_event) only gain rows. If the database holds a
  release, need, Jira version or event, for a component still in the catalog, that the files no
  longer do, or the files add an event dated at or before the release's latest stored one, the
  load raises LoadError before writing anything: history is written once and only appended to.

load() never commits or rolls back: the caller owns the transaction, so a load that fails part-way
leaves nothing behind once the caller rolls back. It takes an advisory lock first, so two loads at
once queue, and the second one reads what the first wrote.

The history tables are read once, with Core selects of the columns needed, and written with
executemany: 10,000 releases and 80,000 events must not become 90,000 ORM objects.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, NamedTuple

from sqlalchemy import delete, insert, select, text, tuple_, update
from sqlalchemy.orm import Session
from thalam_shared import models
from thalam_shared.lifecycle import NOT_IN_FLIGHT, Event, current

from thalam_collector.company import Company, ReleaseRecord
from thalam_collector.problems import LoadError, Problem
from thalam_collector.text import flatten, shown

TABLES: dict[str, type[models.Base]] = {
    "component": models.Component, "dependency": models.Dependency,
    "release": models.Release, "release_need": models.ReleaseNeed,
    "release_event": models.ReleaseEvent, "release_item": models.ReleaseItem,
    "calendar_window": models.CalendarWindow,
}
LOCK = "SELECT pg_advisory_xact_lock(hashtext('thalam.load'))"  # as scripts/ops/db-roles.sql does
CHUNK = 1000  # rows per statement that lists keys, well under a driver's parameter limit
# Without this an ORM bulk insert leaves a NULL column out of the statement, and a run of rows
# whose NULLs differ (an event with a window, then one without) becomes one statement per run:
# 30,000 statements for 80,000 events.
RENDER_NULLS = {"render_nulls": True}


@dataclass(frozen=True)
class Report:
    """What a load did, each table in TABLES order, a table that saw nothing left out.

    added: rows inserted. updated: rows whose columns changed (a component's owner, type,
    lifecycle or description, an item's summary or status, a window's kind or dates). removed:
    rows deleted from the mirrors. retired: components that left the catalog, dated by the load
    that noticed. revived: retired components that came back.
    """

    added: dict[str, int]
    retired: tuple[str, ...]
    warnings: tuple[str, ...]
    updated: dict[str, int] = field(default_factory=dict)
    removed: dict[str, int] = field(default_factory=dict)
    revived: tuple[str, ...] = ()


class _Key(NamedTuple):
    """One event as the history check compares it: the instant is always in UTC."""

    kind: str
    state: str | None
    window: tuple[date, date] | None
    at: datetime


def _key(event: Event) -> _Key:
    # Not event.at itself: an instant in the hour a time zone repeats compares unequal to the same
    # instant in another zone (PEP 495), so a stored event would never match its file.
    return _Key(event.kind, event.state, event.window, event.at.astimezone(UTC))


@dataclass
class _Stored:
    """A release as the database holds it, read once and shared by the check and the appends."""

    id: int
    jira_version_id: str | None
    needs: set[tuple[str, str]] = field(default_factory=set)  # (component name, range)
    events: list[_Key] = field(default_factory=list)  # oldest first


def _read_releases(session: Session) -> dict[tuple[str, str], _Stored]:
    stored: dict[tuple[str, str], _Stored] = {}
    by_id: dict[int, _Stored] = {}
    for release_id, name, version, jira_id in session.execute(
            select(models.Release.id, models.Component.name, models.Release.version,
                   models.Release.jira_version_id)
            .join(models.Component, models.Release.component_id == models.Component.id)):
        by_id[release_id] = stored[(name, version)] = _Stored(release_id, jira_id)
    for release_id, name, spec in session.execute(
            select(models.ReleaseNeed.release_id, models.Component.name, models.ReleaseNeed.spec)
            .join(models.Component, models.ReleaseNeed.component_id == models.Component.id)):
        by_id[release_id].needs.add((name, spec))
    for release_id, kind, state, start, end, at in session.execute(
            select(models.ReleaseEvent.release_id, models.ReleaseEvent.kind,
                   models.ReleaseEvent.state, models.ReleaseEvent.window_start,
                   models.ReleaseEvent.window_end, models.ReleaseEvent.at)
            # Only the files' own history is compared with the files (SPEC-011-R2).
            .where(models.ReleaseEvent.source == "files")):
        window = (start, end) if start is not None and end is not None else None
        by_id[release_id].events.append(_Key(kind, state, window, at.astimezone(UTC)))
    for row in by_id.values():
        row.events.sort(key=lambda k: k.at)
    return stored


def _few(names: list[str]) -> str:
    """The first three names, each through shown(), then 'and N more'."""
    out = [shown(name) for name in names[:3]]
    if len(names) > 3:
        out.append(f"and {len(names) - 3} more")
    return ", ".join(out)


def _named(keys: list[_Key]) -> str:
    """'scoped at <UTC time>' for the first three events, then 'and N more'."""
    return _few([f"{k.state or k.kind} at {k.at.isoformat()}" for k in keys])


def _event_messages(stored: list[_Key], wanted: list[_Key]) -> list[str]:
    """Why the stored events are not a prefix of the file's, or [] when they are.

    Stored events (oldest first) must be the file's oldest ones, so the file may only append. Two
    ways to break that: a stored event the file no longer has, and a new event dated at or before
    the latest stored one (it would rewrite what the release's state or window was by then).
    """
    have, want = set(stored), set(wanted)
    missing = [k for k in stored if k not in want]
    latest = stored[-1].at if stored else datetime.min.replace(tzinfo=UTC)
    late = [k for k in wanted if k not in have and k.at <= latest]
    if not missing and not late:
        return []
    messages = []
    # An edited planned window shows as one stored planned event gone and one new at the same time.
    moved = {m.at for m in missing if m.state == "planned"
             and any(k.state == "planned" and k.at == m.at for k in late)}
    if moved:
        messages.append("a planned release's window can only move with a replan event")
        missing = [k for k in missing if not (k.state == "planned" and k.at in moved)]
        late = [k for k in late if not (k.state == "planned" and k.at in moved)]
    if missing:
        messages.append(f"{len(missing)} event(s) in the database are missing from the files "
                        f"({_named(missing)}); history is written once")
    if late:
        messages.append("a new event is dated before the release's latest stored event "
                        f"({shown(latest.isoformat())}); history is only appended "
                        f"({_named(late)})")
    return messages


def _state_of(events: list[_Key]) -> str:
    state, _ = current(Event(k.kind, k.at, k.state, k.window) for k in events)
    return state


def _history_problems(stored: dict[tuple[str, str], _Stored], company: Company,
                      in_catalog: set[str]) -> list[Problem]:
    """What the database holds that the files do not match. Nothing is written if this finds any.

    Only a component still in the catalog has a manifest to compare with. One that has left keeps
    its releases as they are (R4); it may leave only when none of them is in flight, because no
    manifest can append a cancelled event once the component is gone.
    """
    files = {(r.component, r.version): r for r in company.releases}
    folded = {name.casefold() for name in in_catalog}
    problems: list[Problem] = []
    for (component, version), row in sorted(stored.items()):
        label = f"{component} {version}"
        if component not in in_catalog:
            if component.casefold() in folded:
                continue  # a case-only rename: _case_problems already says so, once
            state = _state_of(row.events)
            if state not in NOT_IN_FLIGHT:
                problems.append(Problem(
                    "catalog/", label,
                    f"{shown(component)} left the catalog but {label} is still {state}: cancel "
                    "or finish it in its manifest first, then remove the component"))
            continue
        record = files.get((component, version))
        if record is None:
            problems.append(Problem("releases/", label, "the database holds this release but the "
                                    "files no longer do; history is written once"))
            continue
        problems += _release_problems(label, row, record, in_catalog)
    return problems


def _release_problems(label: str, row: _Stored, record: ReleaseRecord,
                      in_catalog: set[str]) -> list[Problem]:
    problems: list[Problem] = []
    # A need on a component that has left the catalog stays in the database; the dependent's
    # manifest cannot name it any more, so only the others are compared.
    differ = {n for n in row.needs if n[0] in in_catalog} ^ set(record.needs)
    if differ:
        problems.append(Problem(
            record.file, label, "its needs differ from the ones already loaded "
            f"({_few(sorted({component for component, _ in differ}))}); "
            "a release's needs are written once"))
    if row.jira_version_id != record.jira_version_id:
        problems.append(Problem(record.file, label, "its Jira version differs from the one "
                                "already loaded; it is written once"))
    wanted = _wanted_events(record)
    problems += [Problem(record.file, label, message)
                 for message in _event_messages(row.events, wanted)]
    return problems


def _wanted_events(record: ReleaseRecord) -> list[_Key]:
    return sorted((_key(e) for e in record.events), key=lambda k: k.at)


def _kept_need_warnings(stored: dict[tuple[str, str], _Stored], company: Company,
                        in_catalog: set[str]) -> list[str]:
    """A stored need stays on a component that left the catalog (its dependent's manifest cannot
    name it any more), so an in-flight release that has one can never be satisfied: say so on
    every load until the release is cancelled. The state counts the events this load appends."""
    files = {(r.component, r.version): r for r in company.releases}
    warnings = []
    for (component, version), row in stored.items():
        gone = sorted({name for name, _ in row.needs if name not in in_catalog})
        record = files.get((component, version))
        if not gone or _state_of(_wanted_events(record) if record else row.events) in NOT_IN_FLIGHT:
            continue
        label = flatten(f"{component} {version}", 200)
        warnings += [f"{label} keeps its need on {shown(name)}, which left the catalog; "
                     "it stays blocked until it is cancelled" for name in gone]
    return sorted(warnings)


def _case_problems(rows: dict[str, models.Component], company: Company) -> list[Problem]:
    """component.name is unique case-sensitively; the catalog ignores case in a name."""
    folded = {name.casefold(): name for name in rows}
    problems = []
    for c in company.catalog.components:
        known = folded.get(c.name.casefold())
        if known is not None and known != c.name:
            problems.append(Problem(
                c.file, f"{c.where}.metadata.name",
                f"{shown(c.name)} is already loaded as {shown(known)}; "
                "renaming only the case is not supported"))
    return problems


def _components(session: Session, company: Company, rows: dict[str, models.Component],
                now: datetime, added: Counter[str], updated: Counter[str]
                ) -> tuple[list[str], list[str]]:
    """A mirror; one that leaves the catalog is retired, never deleted. -> (retired, revived)."""
    revived = []
    for c in company.catalog.components:
        row = rows.get(c.name)
        if row is None:
            row = models.Component(name=c.name, owner=c.owner, type=c.type,
                                   lifecycle=c.lifecycle, description=c.description)
            session.add(row)
            rows[c.name] = row
            added["component"] += 1
            continue
        if row.retired_at is not None:
            row.retired_at = None
            revived.append(c.name)
        values = (c.owner, c.type, c.lifecycle, c.description)
        if (row.owner, row.type, row.lifecycle, row.description) != values:
            row.owner, row.type, row.lifecycle, row.description = values
            updated["component"] += 1
    wanted = {c.name for c in company.catalog.components}
    retired = []
    for name, row in sorted(rows.items()):
        if name not in wanted and row.retired_at is None:
            row.retired_at = now
            retired.append(name)
    session.flush()
    return retired, sorted(revived)


def _edges(session: Session, company: Company, ids: dict[str, int], added: Counter[str],
           removed: Counter[str]) -> None:
    """A mirror; the edge set is replaced."""
    want = {(ids[c.name], ids[d]) for c in company.catalog.components for d in c.depends_on}
    have = {(src, dst) for src, dst in session.execute(
        select(models.Dependency.src_id, models.Dependency.dst_id))}
    gone = sorted(have - want)
    edge = tuple_(models.Dependency.src_id, models.Dependency.dst_id)
    for start in range(0, len(gone), CHUNK):
        session.execute(delete(models.Dependency).where(edge.in_(gone[start:start + CHUNK]))
                        .execution_options(synchronize_session=False))
    removed["dependency"] += len(gone)
    new = sorted(want - have)
    if new:
        session.execute(insert(models.Dependency), [{"src_id": s, "dst_id": d} for s, d in new])
    added["dependency"] += len(new)


def _event_values(release_id: int, key: _Key) -> dict[str, Any]:
    start, end = key.window if key.window is not None else (None, None)
    return {"release_id": release_id, "kind": key.kind, "state": key.state,
            "window_start": start, "window_end": end, "at": key.at}


def _releases(session: Session, company: Company, ids: dict[str, int],
              stored: dict[tuple[str, str], _Stored], added: Counter[str]
              ) -> dict[tuple[str, str], int]:
    """Written once, so only additions: new releases (with their needs), then new events."""
    release_ids = {key: row.id for key, row in stored.items()}
    new = [r for r in company.releases if (r.component, r.version) not in stored]
    if new:
        names = {(ids[r.component], r.version): (r.component, r.version) for r in new}
        inserted = session.execute(
            insert(models.Release).returning(
                models.Release.id, models.Release.component_id, models.Release.version),
            [{"component_id": ids[r.component], "version": r.version,
              "jira_version_id": r.jira_version_id} for r in new],
            execution_options=RENDER_NULLS)
        for release_id, component_id, version in inserted:
            release_ids[names[(component_id, version)]] = release_id
        added["release"] += len(new)
        needs = [{"release_id": release_ids[(r.component, r.version)],
                  "component_id": ids[component], "spec": spec}
                 for r in new for component, spec in r.needs]
        if needs:
            session.execute(insert(models.ReleaseNeed), needs)
        added["release_need"] += len(needs)
    events = []
    for record in company.releases:
        release_id = release_ids[(record.component, record.version)]
        row = stored.get((record.component, record.version))
        # The check passed, so the stored events are the file's oldest: only the rest is new.
        fresh = _wanted_events(record)[len(row.events) if row is not None else 0:]
        events += [_event_values(release_id, key) for key in fresh]
    if events:
        session.execute(insert(models.ReleaseEvent), events, execution_options=RENDER_NULLS)
    added["release_event"] += len(events)
    return release_ids


def _items(session: Session, company: Company, release_ids: dict[tuple[str, str], int],
           added: Counter[str], updated: Counter[str], removed: Counter[str]) -> None:
    """A mirror of the Jira files. A release that stays in the database after its component left
    the catalog loses its items once the Jira files stop naming them: that is expected."""
    have = {(release_id, jira_key): (row_id, summary, status) for row_id, release_id, jira_key,
            summary, status in session.execute(select(
                models.ReleaseItem.id, models.ReleaseItem.release_id, models.ReleaseItem.jira_key,
                models.ReleaseItem.summary, models.ReleaseItem.status))}
    wanted = {(release_ids[(i.component, i.version)], i.jira_key): i for i in company.items}
    new = [{"release_id": key[0], "jira_key": key[1], "summary": i.summary, "status": i.status}
           for key, i in wanted.items() if key not in have]
    changed = [{"id": have[key][0], "summary": i.summary, "status": i.status}
               for key, i in wanted.items()
               if key in have and have[key][1:] != (i.summary, i.status)]
    gone = [row_id for key, (row_id, _, _) in have.items() if key not in wanted]
    if new:
        session.execute(insert(models.ReleaseItem), new)
    if changed:
        session.execute(update(models.ReleaseItem), changed)
    for start in range(0, len(gone), CHUNK):
        session.execute(delete(models.ReleaseItem).where(
            models.ReleaseItem.id.in_(gone[start:start + CHUNK])
        ).execution_options(synchronize_session=False))
    added["release_item"] += len(new)
    updated["release_item"] += len(changed)
    removed["release_item"] += len(gone)


def _windows(session: Session, company: Company, added: Counter[str], updated: Counter[str],
             removed: Counter[str]) -> None:
    """A mirror of calendar.yaml."""
    have = {name: (row_id, kind, starts, ends) for row_id, name, kind, starts, ends in
            session.execute(select(models.CalendarWindow.id, models.CalendarWindow.name,
                                   models.CalendarWindow.kind, models.CalendarWindow.starts,
                                   models.CalendarWindow.ends))}
    wanted = {w.name: w for w in company.windows}
    new = [{"name": w.name, "kind": w.kind, "starts": w.starts, "ends": w.ends}
           for name, w in wanted.items() if name not in have]
    changed = [{"id": have[name][0], "kind": w.kind, "starts": w.starts, "ends": w.ends}
               for name, w in wanted.items()
               if name in have and have[name][1:] != (w.kind, w.starts, w.ends)]
    gone = [row[0] for name, row in have.items() if name not in wanted]
    if new:
        session.execute(insert(models.CalendarWindow), new)
    if changed:
        session.execute(update(models.CalendarWindow), changed)
    if gone:
        session.execute(delete(models.CalendarWindow).where(
            models.CalendarWindow.id.in_(gone)).execution_options(synchronize_session=False))
    added["calendar_window"] += len(new)
    updated["calendar_window"] += len(changed)
    removed["calendar_window"] += len(gone)


def _in_order(counts: Counter[str]) -> dict[str, int]:
    return {table: counts[table] for table in TABLES if counts[table]}


def load(session: Session, company: Company, *, now: datetime) -> Report:
    """Make the database match the files, or raise LoadError and write nothing.

    `now` must be timezone-aware. A retired component's retired_at is the time of the load that
    noticed it left the catalog, and it keeps that time on every later load.
    """
    if now.utcoffset() is None:
        raise ValueError("now must be timezone-aware: retired_at is a timestamp with time zone")
    session.execute(text(LOCK))  # two loads queue; the second one then sees the first one's rows
    rows = {c.name: c for c in session.scalars(select(models.Component))}
    stored = _read_releases(session)
    in_catalog = {c.name for c in company.catalog.components}
    problems = _case_problems(rows, company) + _history_problems(stored, company, in_catalog)
    if problems:
        raise LoadError(problems)
    warnings = (*company.warnings, *_kept_need_warnings(stored, company, in_catalog))
    added: Counter[str] = Counter()
    updated: Counter[str] = Counter()
    removed: Counter[str] = Counter()
    retired, revived = _components(session, company, rows, now, added, updated)
    ids = {name: row.id for name, row in rows.items()}
    _edges(session, company, ids, added, removed)
    release_ids = _releases(session, company, ids, stored, added)
    _items(session, company, release_ids, added, updated, removed)
    _windows(session, company, added, updated, removed)
    session.flush()
    return Report(_in_order(added), tuple(retired), warnings, _in_order(updated),
                  _in_order(removed), tuple(revived))
