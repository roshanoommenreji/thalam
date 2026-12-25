"""DORA's four key metrics per team, from rows Thalam already keeps (SPEC-022).

Read-only and honest about thin data. `compute` is pure: histories in, figures out. `read_histories`
is the one read (as thalam_reader, one REPEATABLE READ snapshot); `make dora` prints `render`.

How each figure is made (SPEC-022 questions 1 to 3):
- deployment frequency: `released` events in the window, per week;
- release lead time: `released` minus `scoped` per release, median. It is the release's own
  clock, not the textbook "commit to production": pull-request merge times are seeded, so they
  are not used;
- change failure rate: a release failed if it was later `rolled_back` or its first post-release
  watch was `degraded`. With fewer than `minimum` releases no percentage is shown;
- time to restore: from the first failure signal to the next `healthy` watch or `released` event
  of the same component. A failure with no restore yet is "still open" and is not averaged in.

Free text is never read: no description, no summary (CLAUDE.md rule 4).
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from thalam_shared import models
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting

WINDOW_DAYS = 28
MINIMUM = 3  # releases a team needs before a rate means anything
UNOWNED = "unowned"
HOURS = 3600.0


@dataclass(frozen=True)
class History:
    """One release and everything recorded about it. A blank team is a release with no owner."""

    component: str
    version: str
    team: str
    events: tuple[tuple[datetime, str], ...]  # (at, state), state events only
    watches: tuple[tuple[datetime, str], ...]  # (at, verdict)


@dataclass(frozen=True)
class TeamDora:
    team: str
    window_days: int
    released: int
    per_week: float
    lead_hours: float | None
    lead_n: int
    lead_left_out: int
    failed: int
    failure_rate: float | None  # None when the sample is too small to mean anything
    enough: bool
    minimum: int
    restore_hours: float | None
    restore_n: int
    restore_open: int


def _first(events: Sequence[tuple[datetime, str]], state: str) -> datetime | None:
    return next((at for at, s in events if s == state), None)


def _failed_at(h: History, released_at: datetime) -> datetime | None:
    """When this release first showed a failure signal, or None if it never did."""
    signals = [at for at, s in h.events if s == "rolled_back" and at >= released_at]
    first_watch = min(h.watches, default=None)
    if first_watch is not None and first_watch[1] == "degraded":
        signals.append(first_watch[0])
    return min(signals, default=None)


def _restored_at(failure: datetime, same: Sequence[History]) -> datetime | None:
    """The next healthy watch or release of the same component after the failure."""
    later = [at for h in same for at, v in h.watches if v == "healthy" and at > failure]
    later += [at for h in same for at, s in h.events if s == "released" and at > failure]
    return min(later, default=None)


def compute(histories: Sequence[History], now: datetime, days: int = WINDOW_DAYS,
            minimum: int = MINIMUM) -> list[TeamDora]:
    since = now - timedelta(days=days)
    by_component: dict[str, list[History]] = {}
    for h in histories:
        by_component.setdefault(h.component, []).append(h)
    teams = sorted({h.team or UNOWNED for h in histories})
    out = []
    for name in teams:
        mine = [h for h in histories if (h.team or UNOWNED) == name]
        cohort = [(h, r) for h in mine if (r := _first(h.events, "released")) is not None
                  and since <= r <= now]
        leads, left_out = [], 0
        for h, released_at in cohort:
            scoped = _first(h.events, "scoped")
            if scoped is None or scoped > released_at:
                left_out += 1
            else:
                leads.append((released_at - scoped).total_seconds() / HOURS)
        failures = [(h, f) for h, r in cohort if (f := _failed_at(h, r)) is not None]
        restores, still_open = [], 0
        for h, failure in failures:
            fixed = _restored_at(failure, by_component[h.component])
            if fixed is None:
                still_open += 1
            else:
                restores.append((fixed - failure).total_seconds() / HOURS)
        enough = len(cohort) >= minimum
        out.append(TeamDora(
            name, days, len(cohort), round(len(cohort) / (days / 7), 2),
            round(median(leads), 1) if leads else None, len(leads), left_out,
            len(failures), len(failures) / len(cohort) if enough else None, enough, minimum,
            round(median(restores), 1) if restores else None, len(restores), still_open))
    return out


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def render(rows: Sequence[TeamDora]) -> list[str]:
    """Plain lines for the terminal and the chat; each figure shows its count and its gaps."""
    if not rows:
        return ["no releases are recorded yet"]
    lines: list[str] = []
    for r in rows:
        lines.append(f"{r.team} · last {r.window_days} days")
        if r.released == 0:
            lines.append(f"  no data: no release went out in the last {r.window_days} days")
            continue
        lines.append(f"  deployments: {_n(r.released, 'release')}, {r.per_week:g} a week")
        if r.lead_hours is None:
            lines.append(f"  release lead time: no data ({r.lead_left_out} left out)")
        else:
            lines.append(f"  release lead time: {r.lead_hours:g} h median "
                         f"({_n(r.lead_n, 'release')}, {r.lead_left_out} left out)")
        if r.failure_rate is None:
            lines.append(f"  change failure rate: not enough data "
                         f"({_n(r.released, 'release')}, needs {r.minimum})")
        else:
            lines.append(f"  change failure rate: {r.failure_rate:.0%} "
                         f"({r.failed} of {r.released})")
        if r.restore_hours is None:
            lines.append("  time to restore: no failures to restore" if r.failed == 0
                         else f"  time to restore: no data ({r.restore_open} still open)")
        else:
            lines.append(f"  time to restore: {r.restore_hours:g} h median "
                         f"({r.restore_n} restored, {r.restore_open} still open)")
    lines.append("release lead time runs from `scoped` to `released`; "
                 "it is not commit to production")
    return lines


def read_histories(session: Session) -> list[History]:
    """Every release with its state events and watches. Names and times only."""
    owners = {c.id: (c.name, c.owner) for c in session.execute(
        select(models.Component.id, models.Component.name, models.Component.owner))}
    events: dict[int, list[tuple[datetime, str]]] = {}
    for row in session.execute(select(models.ReleaseEvent.release_id, models.ReleaseEvent.at,
                                      models.ReleaseEvent.state)
                               .where(models.ReleaseEvent.kind == "state")):
        if row.state is not None:
            events.setdefault(row.release_id, []).append((row.at, row.state))
    deployed = {d.id: d.release_id for d in session.execute(
        select(models.Deployment.id, models.Deployment.release_id))}
    watches: dict[int, list[tuple[datetime, str]]] = {}
    for w in session.execute(select(models.WatchRun.deployment_id, models.WatchRun.at,
                                    models.WatchRun.verdict)):
        if w.deployment_id in deployed:
            watches.setdefault(deployed[w.deployment_id], []).append((w.at, w.verdict))
    out = []
    for r in session.execute(select(models.Release.id, models.Release.component_id,
                                    models.Release.version)):
        name, owner = owners[r.component_id]
        out.append(History(name, r.version, owner or "", tuple(sorted(events.get(r.id, []))),
                           tuple(sorted(watches.get(r.id, [])))))
    return out


def read_dora(now: datetime | None = None) -> list[TeamDora]:
    """As thalam_reader, in one REPEATABLE READ transaction so a load cannot show half a history."""
    reader = engine("reader").execution_options(isolation_level="REPEATABLE READ")
    with Session(reader) as session, session.begin():
        histories = read_histories(session)
    return compute(histories, now or datetime.now(UTC))


def main() -> int:
    utf8_output()
    try:
        rows = read_dora()
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except SQLAlchemyError:  # not printed: its text can hold the address and a statement
        print("Postgres is not reachable as thalam_reader: run `make db-up`, `make migrate`, "
              "`make db-roles` and `make load` first.", file=sys.stderr)
        return 1
    print("\n".join(render(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
