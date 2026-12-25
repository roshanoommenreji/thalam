"""`make executor`: python -m thalam_executor [--loop | --watch] (SPEC-007-R8, SPEC-008-R10).

Runs one pass, or passes forever with --loop (every 10 s, any mode) or --watch (live only, every
EXECUTOR_WATCH_SECONDS, 15 by default; it is what lets a Slack approval turn into a Jira version
and a ServiceNow change within seconds). EXECUTOR_MODE decides what a pass may do:
`dry-run` (the default) records what it would do and calls no outside API; `live` writes to Jira
and ServiceNow. Live is chosen by hand, on purpose: nothing here sets it.

Exit codes: 0 done; 1 Postgres unreachable; 2 bad input or a missing setting.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable, Mapping
from typing import Any

import psycopg
from sqlalchemy.exc import SQLAlchemyError
from thalam_shared.console import utf8_output
from thalam_shared.env import MissingSetting, setting
from thalam_shared.notes_age import notes_max_age_minutes
from thalam_shared.proposals import (
    STEP_CLOSE,
    STEP_JIRA,
    STEP_PUBLISH,
    STEP_RELEASE,
    STEP_SNOW,
    expiry_minutes,
    readiness_max_age_minutes,
)

from thalam_executor import run, store
from thalam_executor.jira_write import JiraPublisher, JiraReleaser, JiraWriter
from thalam_executor.snow_write import SnowCloser, SnowWriter

PAUSE_SECONDS = 10
WATCH_DEFAULT, WATCH_MIN, WATCH_MAX = 15, 5, 120
PLACEHOLDERS = frozenset({"", "placeholder"})


def mode_from(read: Callable[[str], str] | None = None) -> str:
    """EXECUTOR_MODE, defaulting to dry-run. Anything else than the two words is refused."""
    try:
        raw = (read or setting)("EXECUTOR_MODE")
    except MissingSetting:
        return run.DRY_RUN
    if raw not in run.MODES:
        raise ValueError(f"EXECUTOR_MODE must be {run.DRY_RUN} or {run.LIVE}")
    return str(raw)


def _real(name: str) -> str:
    value = setting(name)
    if value in PLACEHOLDERS or "<" in value:
        raise MissingSetting(name)
    return value


def writers_from() -> Mapping[str, Any]:
    """Built only in live mode: dry-run never reads a write credential. The two create steps take
    a Writer, the two close steps a Closer (steps.py)."""
    jira = (_real("JIRA_SANDBOX_CLOUD_ID"), _real("JIRA_WRITE_EMAIL"), _real("JIRA_WRITE_TOKEN"),
            _real("JIRA_WRITE_PROJECT"))
    snow = (_real("SERVICENOW_BASE_URL"), _real("SERVICENOW_WRITE_USER"),
            _real("SERVICENOW_WRITE_PASSWORD"))
    return {STEP_JIRA: JiraWriter(*jira), STEP_SNOW: SnowWriter(*snow),
            STEP_RELEASE: JiraReleaser(*jira), STEP_CLOSE: SnowCloser(*snow),
            STEP_PUBLISH: JiraPublisher(*jira)}


def watch_seconds() -> int:
    """EXECUTOR_WATCH_SECONDS, default 15. Anything not a whole number from 5 to 120 gives the
    default, so a typo cannot make the watch hammer Jira or sleep for a day."""
    try:
        value = int(setting("EXECUTOR_WATCH_SECONDS"))
    except (MissingSetting, ValueError):
        return WATCH_DEFAULT
    return value if WATCH_MIN <= value <= WATCH_MAX else WATCH_DEFAULT


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_executor")
    parser.add_argument("--loop", action="store_true", help="keep running, a pass every 10 s")
    parser.add_argument("--watch", action="store_true",
                        help="live only: a pass every EXECUTOR_WATCH_SECONDS (15) until stopped")
    args = parser.parse_args(argv)
    try:
        mode, minutes = mode_from(), expiry_minutes()
        if args.watch and mode != run.LIVE:
            # Dry-run records a `would_do` row on every pass: a pass every few seconds would
            # fill the table. It also must not read a write credential. Refused before either.
            print("watch runs live only: set EXECUTOR_MODE=live (`make executor-watch` does)",
                  file=sys.stderr)
            return 2
        pause = watch_seconds() if args.watch else PAUSE_SECONDS
        writers = writers_from() if mode == run.LIVE else None
        print(f"executor: {mode} mode"
              + (" (nothing is sent anywhere)" if mode == run.DRY_RUN else ""), flush=True)
        while True:
            for line in run.run_once(store.begin_executor, store.read_graph, writers, mode,
                                     minutes, max_age=readiness_max_age_minutes(),
                                     notes_max_age=notes_max_age_minutes()):
                print(line, flush=True)
            if not (args.loop or args.watch):
                return 0
            time.sleep(pause)
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    except (SQLAlchemyError, psycopg.Error):  # not printed: can hold the address and a statement
        print("Postgres is not reachable as thalam_executor: run `make db-up`, `make migrate` "
              "and `make db-roles`", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
