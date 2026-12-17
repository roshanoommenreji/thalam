"""`python -m thalam_checker <component> <version>`: run the readiness gate once (SPEC-009-R8).

Prints the report in fixed words and exits 0 on go, 1 on no-go, 2 on bad input or a missing setting,
3 when Postgres is not reachable. It runs as `thalam_checker` and reads Jira and ServiceNow with
the agent's read-only credentials; a source whose settings are blank is simply unknown. It names no
write setting for either, and a test fails if that changes.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from thalam_agent.jira import JiraSource, LiveJira
from thalam_agent.servicenow import ChangeSource
from thalam_agent.sources import servicenow_from
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting, setting
from thalam_shared.graph import Graph
from thalam_shared.graph_read import load_graph
from thalam_shared.proposals import COMPONENT, VERSION

from thalam_checker import report, run, store
from thalam_checker.evidence import PostgresEvidence

PLACEHOLDERS = frozenset({"", "placeholder"})


@contextmanager
def read_graph() -> Iterator[Graph]:
    reader = engine("checker").execution_options(isolation_level="REPEATABLE READ",
                                                 postgresql_readonly=True)
    with Session(reader) as session, session.begin():
        yield load_graph(session)


def jira_from() -> JiraSource | None:
    try:
        values = [setting(n) for n in ("JIRA_SANDBOX_CLOUD_ID", "JIRA_SANDBOX_EMAIL",
                                       "JIRA_READ_TOKEN")]
    except MissingSetting:
        return None
    if any(v in PLACEHOLDERS or "<" in v for v in values):
        return None
    cloud_id, email, token = values
    return LiveJira(cloud_id, email, token)


def snow_from() -> ChangeSource | None:
    return servicenow_from(setting)


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_checker")
    parser.add_argument("component")
    parser.add_argument("version")
    args = parser.parse_args(argv)
    if not COMPONENT.fullmatch(args.component) or not VERSION.fullmatch(args.version):
        print("a component is a-z, 0-9 and -; a version is three numbers joined by dots",
              file=sys.stderr)
        return 2
    try:
        gate = run.Gate(store.begin_checker, read_graph, jira_from(), snow_from(),
                        PostgresEvidence)
        got = run.run_gate(gate, args.component, args.version, getpass.getuser())
    except run.UnknownRelease:
        print(f"no release {args.component} {args.version} in the database "
              "(`make load` loads the fixture company)", file=sys.stderr)
        return 2
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except (SQLAlchemyError, psycopg.Error):  # not printed: can hold the address and a statement
        print("Postgres is not reachable as thalam_checker: run `make db-up`, `make migrate` "
              "and `make db-roles`", file=sys.stderr)
        return 3
    for line in report.render(f"{args.component} {args.version}", got.verdict, got.results,
                              got.source, got.run_id):
        print(line)
    return 0 if got.verdict == "go" else 1


if __name__ == "__main__":
    raise SystemExit(main())
