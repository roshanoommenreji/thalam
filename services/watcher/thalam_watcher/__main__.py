"""`python -m thalam_watcher <component> <version>`: watch the latest deployment (SPEC-011-R7).

It waits for the window (WATCH_WINDOW_MINUTES, 15) to end, prints the four signals before and
after, and files a proposal to close the records. A person still decides it.

Exit codes: 0 healthy; 1 degraded; 2 nothing to watch, bad input or a missing setting; 3 Postgres
unreachable; 4 unknown.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import psycopg
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from thalam_agent.proposals import PostgresProposals
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting, setting
from thalam_shared.graph import Graph, UnknownName
from thalam_shared.graph_read import load_graph
from thalam_shared.proposals import COMPONENT, VERSION, expiry_minutes

from thalam_watcher import run, store
from thalam_watcher.signals import PrometheusClient
from thalam_watcher.verdict import Signal

DEFAULT_URL = "http://127.0.0.1:9090"
DEFAULT_WINDOW, MIN_WINDOW, MAX_WINDOW = 15, 2, 1440
EXIT = {"healthy": 0, "degraded": 1, "unknown": 4}


@contextmanager
def read_graph() -> Iterator[Graph]:
    reader = engine("watcher").execution_options(isolation_level="REPEATABLE READ",
                                                 postgresql_readonly=True)
    with Session(reader) as session, session.begin():
        yield load_graph(session)


def _setting(name: str, default: str, read: Callable[[str], str] = setting) -> str:
    try:
        return read(name).strip() or default
    except MissingSetting:
        return default


def window_minutes(read: Callable[[str], str] = setting) -> int:
    """WATCH_WINDOW_MINUTES, 15 by default. Out of range is refused, never silently changed."""
    raw = _setting("WATCH_WINDOW_MINUTES", str(DEFAULT_WINDOW), read)
    if not raw.isdigit() or not MIN_WINDOW <= int(raw) <= MAX_WINDOW:
        raise ValueError(f"WATCH_WINDOW_MINUTES must be from {MIN_WINDOW} to {MAX_WINDOW}")
    return int(raw)


def _number(value: float | None) -> str:
    return "?" if value is None else f"{value:.3g}"


def line(signal: Signal) -> str:
    return (f"  {signal.name:<11} before {_number(signal.baseline):<8}"
            f" after {_number(signal.observed):<8} {signal.result}")


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_watcher")
    parser.add_argument("component")
    parser.add_argument("version")
    args = parser.parse_args(argv)
    if not COMPONENT.fullmatch(args.component) or not VERSION.fullmatch(args.version):
        print("a component is a-z, 0-9 and -; a version is three numbers joined by dots",
              file=sys.stderr)
        return 2
    try:
        minutes = expiry_minutes()
        watch = run.Watch(store.begin_watcher, read_graph,
                          PrometheusClient(_setting("PROMETHEUS_URL", DEFAULT_URL)),
                          PostgresProposals(minutes, store.begin_watcher),
                          window_minutes(), minutes,
                          say=lambda text: print(text, flush=True))
        got = run.run_watch(watch, args.component, args.version, getpass.getuser())
    except (run.CannotWatch, UnknownName, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("stopped: nothing was stored", file=sys.stderr)
        return 2
    except (SQLAlchemyError, psycopg.Error):  # not printed: can hold the address and a statement
        print("Postgres is not reachable as thalam_watcher: run `make db-up`, `make migrate` "
              "and `make db-roles`", file=sys.stderr)
        return 3
    print(f"watch {got.run_id}: {args.component} {args.version} is {got.verdict}")
    for signal in got.signals:
        print(line(signal))
    print(got.note)
    return EXIT[got.verdict]


if __name__ == "__main__":
    raise SystemExit(main())
