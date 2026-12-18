"""The watcher's database (SPEC-011-R6, R12). Runs as `thalam_watcher`, which reads the graph and
the deployments, appends its runs and signals, and may file a proposal. Time is the database's."""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime

from sqlalchemy import Connection, text
from thalam_shared.db import engine

from thalam_watcher.verdict import Signal


def begin_watcher() -> AbstractContextManager[Connection]:
    return engine("watcher").begin()


def latest_deployment(connection: Connection, component: str,
                      version: str) -> tuple[int, datetime] | None:
    row = connection.execute(text(
        "SELECT d.id, d.at FROM deployment d JOIN release r ON r.id = d.release_id"
        " JOIN component c ON c.id = r.component_id WHERE c.name = :c AND r.version = :v"
        " ORDER BY d.at DESC, d.id DESC LIMIT 1"), {"c": component, "v": version}).first()
    return None if row is None else (int(row[0]), row[1])


def seconds_left(connection: Connection, deployment_id: int, window_minutes: int) -> float:
    return float(connection.execute(text(
        "SELECT extract(epoch FROM at + make_interval(mins => :w) - clock_timestamp())"
        " FROM deployment WHERE id = :d"),
        {"d": deployment_id, "w": window_minutes}).scalar_one())


def open_close(connection: Connection, component: str, version: str,
               expiry_minutes: int) -> int | None:
    """A close proposal for this release that may still be acted on."""
    found = connection.execute(text(
        "SELECT p.id FROM proposal p WHERE p.kind IN ('release_close', 'release_close_issues')"
        " AND p.component = :c AND p.version = :v AND p.status = 'pending'"
        " AND p.at > now() - make_interval(mins => :m)"
        " AND NOT EXISTS (SELECT 1 FROM outcome o WHERE o.proposal_id = p.id)"
        " ORDER BY p.id DESC LIMIT 1"),
        {"c": component, "v": version, "m": expiry_minutes}).scalar_one_or_none()
    return None if found is None else int(found)


def write_run(connection: Connection, deployment_id: int, verdict: str, window_minutes: int,
              signals: tuple[Signal, ...]) -> int:
    run_id = int(connection.execute(text(
        "INSERT INTO watch_run (deployment_id, verdict, window_minutes)"
        " VALUES (:d, :v, :w) RETURNING id"),
        {"d": deployment_id, "v": verdict, "w": window_minutes}).scalar_one())
    connection.execute(text(
        "INSERT INTO watch_signal (watch_run_id, name, baseline, observed, result)"
        " VALUES (:r, :n, :b, :o, :s)"),
        [{"r": run_id, "n": s.name, "b": s.baseline, "o": s.observed, "s": s.result}
         for s in signals])
    return run_id
