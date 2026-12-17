"""`python -m thalam_noter <component> <version>`: make one notes draft (SPEC-010-R11).

Prints the three renderings in fixed words and exits 0 when a draft was stored, 2 on bad input or a
missing setting, 3 when Postgres is not reachable. It runs as `thalam_noter`, reads Jira with the
agent's read-only credentials and asks the local model for the wording. It names no write setting
for Jira or ServiceNow, and a test fails if that changes. Nothing leaves Postgres.
"""

from __future__ import annotations

import argparse
import getpass
import sys

import psycopg
from sqlalchemy.exc import SQLAlchemyError
from thalam_agent.jira import JiraSource, LiveJira
from thalam_agent.model import OllamaModel
from thalam_shared.console import utf8_output
from thalam_shared.env import MissingSetting, setting
from thalam_shared.proposals import COMPONENT, VERSION

from thalam_noter import report, run, store

PLACEHOLDERS = frozenset({"", "placeholder"})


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


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_noter")
    parser.add_argument("component")
    parser.add_argument("version")
    args = parser.parse_args(argv)
    if not COMPONENT.fullmatch(args.component) or not VERSION.fullmatch(args.version):
        print("a component is a-z, 0-9 and -; a version is three numbers joined by dots",
              file=sys.stderr)
        return 2
    try:
        model = OllamaModel(setting("LLM_LOCAL_MODEL"), setting("LLM_LOCAL_BASE_URL"))
        notes = run.Notes(store.begin_noter, jira_from(), model)
        got = run.run_notes(notes, args.component, args.version, getpass.getuser())
    except run.UnknownRelease:
        print(f"no release {args.component} {args.version} in the database "
              "(`make load` loads the fixture company)", file=sys.stderr)
        return 2
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except (SQLAlchemyError, psycopg.Error):  # not printed: can hold the address and a statement
        print("Postgres is not reachable as thalam_noter: run `make db-up`, `make migrate` "
              "and `make db-roles`", file=sys.stderr)
        return 3
    for line in report.render(got):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
