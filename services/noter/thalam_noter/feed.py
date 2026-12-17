"""`python -m thalam_noter.feed [file]`: write the iCal feed, print the week (SPEC-010-R11).

Reads the release graph as `thalam_noter` (SELECT only) and writes one file, `thalam-calendar.ics`
by default, which is git-ignored. Subscribe to it or import it into a calendar client by hand. It
writes nothing to Postgres and calls nothing outside the laptop. Exit codes: 0 written, 2 bad
input, 3 Postgres not reachable.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from thalam_shared import digest, ical
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.graph import Graph
from thalam_shared.graph_read import load_graph

DEFAULT = Path("thalam-calendar.ics")


@contextmanager
def read_graph() -> Iterator[Graph]:
    reader = engine("noter").execution_options(isolation_level="REPEATABLE READ",
                                               postgresql_readonly=True)
    with Session(reader) as session, session.begin():
        yield load_graph(session)


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def write(graph: Graph, path: Path, now: datetime, today: date) -> list[str]:
    """Write the feed and return the digest's lines."""
    path.write_bytes(ical.render(ical.events(graph), now).encode("utf-8"))
    return digest.week(graph, monday(today))


def main(argv: list[str] | None = None,
         graph_source: Callable[[], AbstractContextManager[Graph]] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_noter.feed")
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    if args.file.suffix != ".ics":
        print("the file must end in .ics", file=sys.stderr)
        return 2
    try:
        source = graph_source or read_graph
        with source() as graph:
            lines = write(graph, args.file, datetime.now(UTC), args.today or date.today())
    except (SQLAlchemyError, psycopg.Error):  # not printed: can hold the address and a statement
        print("Postgres is not reachable as thalam_noter: run `make db-up`, `make migrate` "
              "and `make db-roles`", file=sys.stderr)
        return 3
    print(f"wrote {args.file}")
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
