"""The agent reads the latest stored readiness run, and never runs one (SPEC-009-R11).

The gate writes `check_run` and `check_result` under its own database role. The agent's role may
SELECT them and nothing more, so a chat cannot start a run, edit a result or make a stale one look
fresh. Every value read back is a fixed word or a short key the database itself checks, and the
sentences come from the shared table, so nothing a person wrote reaches an answer (rule 4).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError
from thalam_shared.db import engine
from thalam_shared.readiness_words import SENTENCE, WORD


class ReadinessUnavailable(Exception):
    """The stored runs could not be read."""


@dataclass(frozen=True)
class Row:
    name: str
    severity: str
    result: str
    reason: str
    evidence: str


@dataclass(frozen=True)
class Latest:
    run_id: int
    verdict: str  # go | no-go
    minutes: int  # how old, by the database's clock
    fresh: bool  # young enough to back a go
    source: str  # seeded | live
    rows: tuple[Row, ...]


class ReadinessSource(Protocol):
    @property
    def max_age_minutes(self) -> int: ...

    def latest(self, component: str, version: str) -> Latest | None: ...


_POINTER = re.compile(r"[A-Za-z0-9._@:#-]{1,60}")  # the database checks the same pattern


def _agent_connection() -> AbstractContextManager[Connection]:
    return engine("agent").connect()


class PostgresReadiness:
    def __init__(self, max_age_minutes: int,
                 connect: Callable[[], AbstractContextManager[Connection]] = _agent_connection,
                 ) -> None:
        self._max = max_age_minutes
        self._connect = connect

    @property
    def max_age_minutes(self) -> int:
        return self._max

    def latest(self, component: str, version: str) -> Latest | None:
        try:
            with self._connect() as connection:
                head = connection.execute(text(
                    "SELECT c.id, c.verdict, c.source,"
                    " (extract(epoch FROM now() - c.at) / 60)::int AS minutes,"
                    " (now() - c.at <= make_interval(mins => :max)) AS fresh"
                    " FROM check_run c JOIN release r ON r.id = c.release_id"
                    " JOIN component k ON k.id = r.component_id"
                    " WHERE k.name = :c AND r.version = :v ORDER BY c.at DESC, c.id DESC LIMIT 1"),
                    {"c": component, "v": version, "max": self._max}).first()
                if head is None:
                    return None
                rows = connection.execute(text(
                    "SELECT name, severity, result, reason, evidence FROM check_result"
                    " WHERE check_run_id = :i ORDER BY id"), {"i": head.id}).all()
        except SQLAlchemyError:  # not chained: its text can hold the address and a statement
            raise ReadinessUnavailable from None
        return Latest(head.id, head.verdict, head.minutes, head.fresh, head.source,
                      tuple(Row(r.name, r.severity, r.result, r.reason, r.evidence)
                            for r in rows))


def lines(label: str, latest: Latest, max_age_minutes: int) -> tuple[str, ...]:
    """The answer, line by line, in fixed words: the verdict, how old, what failed, where from."""
    out = [f"readiness of {label}: {latest.verdict} (run {latest.run_id}, "
           f"{latest.minutes} min old)"]
    if not latest.fresh:
        out.append(f"this run is older than {max_age_minutes} minutes, so a go cannot rest on "
                   "it: run `make check` again")
    for r in latest.rows:
        if r.result == "pass":
            continue
        reason = SENTENCE.get(r.reason, "no reason recorded")
        pointer = f" [{r.evidence}]" if _POINTER.fullmatch(r.evidence) else ""
        out.append(f"{WORD.get(r.result, 'UNKNOWN')} · {r.severity} · {r.name} · {reason}"
                   f"{pointer}")
    passed = sum(r.result == "pass" for r in latest.rows)
    out.append(f"{passed} of {len(latest.rows)} checks pass")
    out.append("evidence: seeded, not from a real pipeline" if latest.source == "seeded"
               else f"evidence: {latest.source}")
    return tuple(out)
