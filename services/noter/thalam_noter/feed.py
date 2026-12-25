"""`python -m thalam_noter.feed [file]`: write the iCal feed, print the week (SPEC-010-R11).

Reads the release graph as `thalam_noter` (SELECT only) and writes one file, `thalam-calendar.ics`
by default, which is git-ignored. Subscribe to it or import it into a calendar client by hand. It
writes nothing to Postgres and calls nothing outside the laptop. Exit codes: 0 written, 2 bad
input, 3 Postgres not reachable.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from thalam_shared import digest, ical
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting, setting
from thalam_shared.graph import Graph
from thalam_shared.graph_read import load_graph

DEFAULT = Path("thalam-calendar.ics")


@contextmanager
def read_graph() -> Iterator[Graph]:
    reader = engine("noter").execution_options(isolation_level="REPEATABLE READ",
                                               postgresql_readonly=True)
    with Session(reader) as session, session.begin():
        yield load_graph(session)


monday = digest.monday


def write(graph: Graph, path: Path, now: datetime, today: date,
          changes: Mapping[str, ical.ChangeWindow | None] | None = None) -> list[str]:
    """Write the feed and return the digest's lines. With `changes` (SPEC-023-R5) each release in
    flight with a usable ServiceNow window gets an event, and the rest are named in the digest."""
    found, gaps = ical.change_events(graph, changes) if changes is not None else ([], [])
    path.write_bytes(ical.render(ical.events(graph, found), now).encode("utf-8"))
    return digest.week(graph, monday(today), gaps)


def read_changes(graph: Graph) -> Mapping[str, ical.ChangeWindow | None] | None:
    """The planned window of each release in flight, read with the read-only ServiceNow account.
    None when ServiceNow is not set up or does not answer: the feed is then written without
    change events, and says so, rather than naming every release as a gap."""
    from thalam_agent.servicenow import ChangeUnavailable, LiveServiceNow

    try:
        snow = LiveServiceNow(setting("SERVICENOW_BASE_URL"), setting("SERVICENOW_READ_USER"),
                              setting("SERVICENOW_READ_PASSWORD"))
    except (MissingSetting, ValueError):
        return None
    out: dict[str, ical.ChangeWindow | None] = {}
    try:
        for r in graph.releases:
            if r.in_flight:
                found = snow.change(r.component, r.version)
                out[r.label] = (ical.ChangeWindow(found.number, found.start, found.end)
                                if found else None)
    except ChangeUnavailable:
        return None
    return out


def main(argv: list[str] | None = None,
         graph_source: Callable[[], AbstractContextManager[Graph]] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_noter.feed")
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    parser.add_argument("--change-windows", action="store_true",
                        help="add each release's ServiceNow change window (read-only account)")
    args = parser.parse_args(argv)
    if args.file.suffix != ".ics":
        print("the file must end in .ics", file=sys.stderr)
        return 2
    try:
        source = graph_source or read_graph
        with source() as graph:
            changes = read_changes(graph) if args.change_windows else None
            lines = write(graph, args.file, datetime.now(UTC), args.today or date.today(), changes)
    except (SQLAlchemyError, psycopg.Error):  # not printed: can hold the address and a statement
        print("Postgres is not reachable as thalam_noter: run `make db-up`, `make migrate` "
              "and `make db-roles`", file=sys.stderr)
        return 3
    print(f"wrote {args.file}")
    if args.change_windows and changes is None:
        print("change windows not added: ServiceNow is not set up or did not answer")
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
