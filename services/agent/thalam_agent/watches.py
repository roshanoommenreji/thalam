"""The agent reads the latest stored post-release watch, and never runs one (SPEC-011-R13).

The watcher writes `watch_run` and `watch_signal` under its own database role. The agent's role may
SELECT them and nothing more, so a chat cannot start a watch or edit one. What is read back is a
number or a word the database itself checks (rule 4).
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError
from thalam_shared.db import engine
from thalam_shared.watch_words import ORDER, signal_line

Reading = tuple[str, float | None, float | None, str]  # name, before, after, result


class WatchUnavailable(Exception):
    """The stored watches could not be read."""


@dataclass(frozen=True)
class Watched:
    run_id: int
    verdict: str  # healthy | degraded | unknown
    minutes: int  # how old, by the database's clock
    signals: tuple[Reading, ...]


class WatchSource(Protocol):
    def latest(self, component: str, version: str) -> Watched | None: ...


def _agent_connection() -> AbstractContextManager[Connection]:
    return engine("agent").connect()


class PostgresWatches:
    def __init__(self, connect: Callable[[], AbstractContextManager[Connection]]
                 = _agent_connection) -> None:
        self._connect = connect

    def latest(self, component: str, version: str) -> Watched | None:
        try:
            with self._connect() as connection:
                head = connection.execute(text(
                    "SELECT w.id, w.verdict,"
                    " (extract(epoch FROM now() - w.at) / 60)::int AS minutes"
                    " FROM watch_run w JOIN deployment d ON d.id = w.deployment_id"
                    " JOIN release r ON r.id = d.release_id"
                    " JOIN component k ON k.id = r.component_id"
                    " WHERE k.name = :c AND r.version = :v ORDER BY w.at DESC, w.id DESC LIMIT 1"),
                    {"c": component, "v": version}).first()
                if head is None:
                    return None
                rows = connection.execute(text(
                    "SELECT name, baseline, observed, result FROM watch_signal"
                    " WHERE watch_run_id = :i"), {"i": head.id}).all()
        except SQLAlchemyError:  # not chained: its text can hold the address and a statement
            raise WatchUnavailable from None
        found = sorted(rows, key=lambda r: ORDER.index(r.name))
        return Watched(head.id, head.verdict, head.minutes,
                       tuple((r.name, r.baseline, r.observed, r.result) for r in found))


def lines(label: str, watched: Watched) -> tuple[str, ...]:
    """The answer in fixed words: the verdict, how old, and the four numbers."""
    out = [f"post-release watch of {label}: {watched.verdict} (watch run {watched.run_id}, "
           f"{watched.minutes} min old)"]
    out += [signal_line(*s) for s in watched.signals]
    if watched.verdict == "degraded":
        out.append("rolling back is for a person to do; Thalam does not do it")
    elif watched.verdict == "unknown":
        out.append("the watch could not see enough to say, so nothing was filed")
    out.append("this is the stored result: `make watch` takes a new one, the chat never does")
    return tuple(out)
