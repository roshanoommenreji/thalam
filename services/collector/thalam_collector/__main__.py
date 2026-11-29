"""python -m thalam_collector load <company folder>: `make load` (SPEC-002-R4..R7).

Checks every file first; on any problem it prints them all (file, field, message) and writes
nothing. Then it loads as thalam_loader, in one transaction.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting

from thalam_collector.company import read_company
from thalam_collector.load import load
from thalam_collector.problems import LoadError


def main(argv: list[str] | None = None) -> int:
    utf8_output()  # a problem can quote a file's non-ASCII text
    parser = argparse.ArgumentParser(prog="thalam_collector")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("load", help="load a company folder").add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    try:
        company = read_company(args.folder)
        with Session(engine("loader")) as session, session.begin():
            report = load(session, company, now=datetime.now(UTC))
    except LoadError as exc:
        for problem in exc.problems:
            print(f"problem: {problem}", file=sys.stderr)
        print("nothing was written", file=sys.stderr)
        return 1
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except OperationalError:
        print("Postgres is not reachable as thalam_loader: run `make db-up`, `make migrate` and "
              "`make db-roles`", file=sys.stderr)
        return 1
    for warning in report.warnings:
        print(f"warning: {warning}")
    added = ", ".join(f"{n} {table}" for table, n in report.added.items()) or "nothing new"
    retired = f"; retired: {', '.join(report.retired)}" if report.retired else ""
    print(f"loaded: {added}{retired}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
