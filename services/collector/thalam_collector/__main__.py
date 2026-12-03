"""python -m thalam_collector load <company folder>: `make load` (SPEC-002-R4..R7).

Checks every file first; on any problem it prints them (file, field, message; at most 50) and
writes nothing. Then it loads as thalam_loader, in one transaction.

Exit codes, as live contract K7 rule 3 freezes them:
  0  loaded, or nothing was new
  1  the load did not happen, and stderr says why:
     - the files have problems; nothing was written
     - Postgres is unreachable or refused the login (`make ask` exits 1 for this too)
     - the database failed the load (a load that did not finish is rolled back; a connection
       that drops during COMMIT leaves the outcome unknown)
  2  a usage error, a folder that is not there, or a setting missing from .env
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting

from thalam_collector.company import read_company
from thalam_collector.load import Report, load
from thalam_collector.problems import LoadError, Problem
from thalam_collector.text import flatten, shown

EXIT_LOADED = 0
EXIT_PROBLEMS = 1
EXIT_USAGE = 2
EXIT_DATABASE = 1  # K7 groups it with a problem; 3 is `make ask`'s "answered, with blockers"
MAX_PROBLEMS = 50  # a bad manifest can make thousands; the first 50 say what to fix
UNREACHABLE = ("Postgres is not reachable as thalam_loader: run `make db-up`, `make migrate` and "
               "`make db-roles`")


def _is_folder(path: Path) -> bool:
    try:
        return path.is_dir()
    except (OSError, ValueError):
        return False


def _print_problems(problems: list[Problem]) -> None:
    for problem in problems[:MAX_PROBLEMS]:
        # The file name is the one part of a problem that no reader has flattened.
        print(f"problem: {Problem(flatten(problem.file, 200), problem.field, problem.message)}",
              file=sys.stderr)
    if len(problems) > MAX_PROBLEMS:
        print(f"and {len(problems) - MAX_PROBLEMS} more", file=sys.stderr)
    print("nothing was written", file=sys.stderr)


def _database_failed(exc: DBAPIError | psycopg.Error) -> None:
    """Say what failed without str(exc): that carries SQL text, which can quote file text."""
    original = exc.orig if isinstance(exc, DBAPIError) else exc
    state: str | None = getattr(original, "sqlstate", None)
    connecting = isinstance(exc, OperationalError | psycopg.OperationalError) and (
        state is None or state.startswith(("08", "28", "57P0")))
    if connecting:
        print(UNREACHABLE, file=sys.stderr)
        return
    hints = {"42501": ": run `make db-roles`", "42P01": ": run `make migrate` first"}
    hint = hints.get(state or "", "")
    print(f"load failed: {type(original).__name__}, SQLSTATE {state}{hint}", file=sys.stderr)


def _counts(by_table: dict[str, int], *, count_first: bool) -> str:
    return ", ".join(f"{n} {table}" if count_first else f"{table} {n}"
                     for table, n in by_table.items())


def _summary(report: Report) -> str:
    line = f"loaded: {_counts(report.added, count_first=True) or 'nothing new'}"
    if report.retired:
        line += f"; retired: {', '.join(report.retired)}"
    if report.updated:
        line += f"; updated: {_counts(report.updated, count_first=False)}"
    if report.removed:
        line += f"; removed: {_counts(report.removed, count_first=False)}"
    if report.revived:
        line += f"; revived: {', '.join(report.revived)}"
    return line


def main(argv: list[str] | None = None) -> int:
    utf8_output()  # a problem can quote a file's non-ASCII text
    parser = argparse.ArgumentParser(prog="thalam_collector")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("load", help="load a company folder").add_argument("folder", type=Path)
    args = parser.parse_args(argv)  # a usage error exits 2 by itself
    if not _is_folder(args.folder):
        print(f"no such folder: {shown(str(args.folder))}", file=sys.stderr)
        return EXIT_USAGE
    try:
        company = read_company(args.folder)
        with Session(engine("loader")) as session, session.begin():
            report = load(session, company, now=datetime.now(UTC))
    except LoadError as exc:
        _print_problems(exc.problems)
        return EXIT_PROBLEMS
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return EXIT_USAGE
    except (DBAPIError, psycopg.Error) as exc:
        _database_failed(exc)
        return EXIT_DATABASE
    for warning in report.warnings:
        print(f"warning: {warning}")
    print(_summary(report))
    return EXIT_LOADED


if __name__ == "__main__":
    raise SystemExit(main())
