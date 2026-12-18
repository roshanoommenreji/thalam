"""`python -m thalam_watcher.deploy <component> <version>`: a stand-in for a delivery pipeline
(SPEC-011-R2). It records that the release went out and moves it from `change_approved` through
`deploying` to `verifying`, as `thalam_loader`, the way the seeded evidence stands in for CI.

Exit codes: 0 recorded; 2 the release cannot be deployed or bad input; 3 Postgres unreachable.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager

import psycopg
from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting
from thalam_shared.proposals import COMPONENT, VERSION


class CannotDeploy(LookupError):
    """There is no such release, or its change is not approved."""


def begin_loader() -> AbstractContextManager[Connection]:
    return engine("loader").begin()


def deploy(begin: Callable[[], AbstractContextManager[Connection]], component: str,
           version: str, deployed_by: str) -> int:
    with begin() as connection:
        key = f"deploy:{component}@{version}"
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})
        release_id = connection.execute(text(
            "SELECT r.id FROM release r JOIN component c ON c.id = r.component_id"
            " WHERE c.name = :c AND r.version = :v"),
            {"c": component, "v": version}).scalar_one_or_none()
        if release_id is None:
            raise CannotDeploy(f"no release {component} {version} (`make load` loads them)")
        state, future = connection.execute(text(
            "SELECT (SELECT state FROM release_event WHERE release_id = :r AND state IS NOT NULL"
            "        ORDER BY at DESC LIMIT 1),"
            "       EXISTS (SELECT 1 FROM release_event WHERE release_id = :r"
            "               AND at >= clock_timestamp())"), {"r": release_id}).one()
        if state != "change_approved":
            raise CannotDeploy(f"{component} {version} is {state}: only a release whose change is"
                               " approved can be deployed")
        if future:  # the new events would sort before it, and the state would not change
            raise CannotDeploy(f"{component} {version} has an event dated in the future")
        number = int(connection.execute(text(
            "INSERT INTO deployment (release_id, deployed_by) VALUES (:r, :u) RETURNING id"),
            {"r": release_id, "u": deployed_by}).scalar_one())
        for new in ("deploying", "verifying"):
            connection.execute(text(
                "INSERT INTO release_event (release_id, kind, state, at, source)"
                " VALUES (:r, 'state', :s, clock_timestamp(), 'runtime')"),
                {"r": release_id, "s": new})
    return number


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_watcher.deploy")
    parser.add_argument("component")
    parser.add_argument("version")
    args = parser.parse_args(argv)
    if not COMPONENT.fullmatch(args.component) or not VERSION.fullmatch(args.version):
        print("a component is a-z, 0-9 and -; a version is three numbers joined by dots",
              file=sys.stderr)
        return 2
    try:
        number = deploy(begin_loader, args.component, args.version, getpass.getuser())
    except CannotDeploy as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except (SQLAlchemyError, psycopg.Error):  # not printed: can hold the address and a statement
        print("Postgres is not reachable as thalam_loader: run `make db-up`, `make migrate` "
              "and `make db-roles`", file=sys.stderr)
        return 3
    print(f"deployment {number}: {args.component} {args.version} is now verifying. "
          "Watch it with the watcher.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
