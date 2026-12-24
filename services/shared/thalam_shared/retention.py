"""How long the data is kept, and the purge that enforces it (SPEC-019-R6, R7, R8).

Two clocks, both settings: chat text (the question in an audit row, and the chat's saved state)
lives `RETENTION_TEXT_DAYS` (default 30); audit rows, proposals, decisions, executions and outcomes
live `RETENTION_RECORD_DAYS` (default 365). The proposal chain is the evidence that a release was
approved, so it is never kept for less than the audit trail that mentions it.

`python -m thalam_shared.retention` is a dry run that prints counts and changes nothing;
`--apply` does it. It runs as `thalam_purger`, a role that may replace the audit question, delete
from the named tables and read the few columns it needs to find old rows, and nothing else.

The audit row's other columns are kept: they name no one but the actor, and they say what the app
did. Only the words a person typed are replaced, by a marker, so a count of turns stays true.
Every step is its own transaction, so a failure part-way leaves the earlier steps done and the
later ones for the next run. Time is the database's (`now()`), as everywhere else.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

import psycopg
from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting, setting

MARKER = "[purged]"
DEFAULT_TEXT_DAYS = 30
DEFAULT_RECORD_DAYS = 365
MAX_DAYS = 3650

Begin = Callable[[], AbstractContextManager[Connection]]


@dataclass(frozen=True)
class Policy:
    text_days: int = DEFAULT_TEXT_DAYS
    record_days: int = DEFAULT_RECORD_DAYS

    def __post_init__(self) -> None:
        for name, days in (("RETENTION_TEXT_DAYS", self.text_days),
                           ("RETENTION_RECORD_DAYS", self.record_days)):
            if not 1 <= days <= MAX_DAYS:
                raise ValueError(f"{name} must be from 1 to {MAX_DAYS} days: 0 would keep nothing")
        if self.record_days < self.text_days:
            raise ValueError("RETENTION_RECORD_DAYS must not be shorter than RETENTION_TEXT_DAYS")


def _days(name: str, default: int, read: Callable[[str], str]) -> int:
    try:
        raw = read(name)
    except MissingSetting:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{name} must be a whole number of days") from None


def policy_from_settings(read: Callable[[str], str] = setting) -> Policy:
    return Policy(_days("RETENTION_TEXT_DAYS", DEFAULT_TEXT_DAYS, read),
                  _days("RETENTION_RECORD_DAYS", DEFAULT_RECORD_DAYS, read))


@dataclass(frozen=True)
class Counts:
    questions: int = 0  # audit questions replaced
    threads: int = 0  # chat threads whose saved state was deleted
    audit: int = 0  # audit rows deleted
    proposals: int = 0  # proposals deleted, with their decisions, executions and outcomes

    def total(self) -> int:
        return self.questions + self.threads + self.audit + self.proposals

    def line(self) -> str:
        return (f"questions {self.questions}, chat threads {self.threads}, "
                f"audit rows {self.audit}, proposals {self.proposals}")


# A chat thread is old when it has audit rows and the newest is older than the text clock. A thread
# with no audit row is left alone: a turn's first audit row can follow its first checkpoint.
OLD_THREADS = """
    SELECT a.actor || ':' || a.thread AS thread_id
    FROM audit_event a GROUP BY a.actor, a.thread
    HAVING max(a.at) < now() - make_interval(days => :days)
"""
CHECKPOINT_TABLES = ("agent.checkpoint_writes", "agent.checkpoint_blobs", "agent.checkpoints")
OLD_PROPOSALS = "SELECT id FROM proposal WHERE at < now() - make_interval(days => :days)"
CHILDREN = ("decision", "execution", "outcome", "approval_notice")


def _one(connection: Connection, sql: str, days: int) -> int:
    return int(connection.execute(text(sql), {"days": days}).scalar_one())


def _count(connection: Connection, policy: Policy) -> Counts:
    return Counts(
        questions=_one(connection, "SELECT count(*) FROM audit_event WHERE question <> '"
                       + MARKER + "' AND at < now() - make_interval(days => :days)",
                       policy.text_days),
        threads=_one(connection, "SELECT count(DISTINCT thread_id) FROM agent.checkpoints"
                     f" WHERE thread_id IN ({OLD_THREADS})", policy.text_days),
        audit=_one(connection, "SELECT count(*) FROM audit_event"
                   " WHERE at < now() - make_interval(days => :days)", policy.record_days),
        proposals=_one(connection, f"SELECT count(*) FROM ({OLD_PROPOSALS}) old",
                       policy.record_days))


def _replace_questions(connection: Connection, days: int) -> int:
    return connection.execute(text(
        f"UPDATE audit_event SET question = '{MARKER}' WHERE question <> '{MARKER}'"
        " AND at < now() - make_interval(days => :days)"), {"days": days}).rowcount


def _delete_threads(connection: Connection, days: int) -> int:
    found = _one(connection, "SELECT count(DISTINCT thread_id) FROM agent.checkpoints"
                 f" WHERE thread_id IN ({OLD_THREADS})", days)
    for table in CHECKPOINT_TABLES:
        connection.execute(text(f"DELETE FROM {table} WHERE thread_id IN ({OLD_THREADS})"),
                           {"days": days})
    return found


def _delete_audit(connection: Connection, days: int) -> int:
    return connection.execute(text(
        "DELETE FROM audit_event WHERE at < now() - make_interval(days => :days)"),
        {"days": days}).rowcount


def _delete_proposals(connection: Connection, days: int) -> int:
    for table in CHILDREN:  # children first: they point at the proposal
        connection.execute(text(f"DELETE FROM {table} WHERE proposal_id IN ({OLD_PROPOSALS})"),
                           {"days": days})
    return connection.execute(text(
        "DELETE FROM proposal WHERE at < now() - make_interval(days => :days)"),
        {"days": days}).rowcount


def preview(begin: Begin, policy: Policy) -> Counts:
    """What a purge would do right now. Reads only."""
    with begin() as connection:
        return _count(connection, policy)


def purge(begin: Begin, policy: Policy) -> Counts:
    """Do it. One transaction per step; a purge that found something leaves one audit row."""
    steps: list[tuple[str, Callable[[Connection, int], int], int]] = [
        ("questions", _replace_questions, policy.text_days),
        ("threads", _delete_threads, policy.text_days),
        ("audit", _delete_audit, policy.record_days),
        ("proposals", _delete_proposals, policy.record_days)]
    done: dict[str, int] = {}
    for name, step, days in steps:
        with begin() as connection:
            done[name] = step(connection, days)
    counts = Counts(**done)
    if counts.total():
        with begin() as connection:
            connection.execute(text(
                "INSERT INTO audit_event (actor, thread, question, lookup, component, version,"
                " outcome, verdict, model, screen) VALUES ('retention', 'purge', 'retention purge',"
                " 'retention', '', '', 'answered', :counts, 'none', '')"),
                {"counts": "purged: " + counts.line()})
    return counts


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_shared.retention",
                                     description="Enforce how long the data is kept (SPEC-019).")
    parser.add_argument("--apply", action="store_true",
                        help="do it; without this, only print what would be purged")
    args = parser.parse_args(argv)
    try:
        policy = policy_from_settings()
        begin: Begin = lambda: engine("purger").begin()  # noqa: E731
        if args.apply:
            print(f"retention: purged {purge(begin, policy).line()}")
        else:
            print(f"retention: dry run, nothing changed. Would purge "
                  f"{preview(begin, policy).line()} (text {policy.text_days} days, "
                  f"records {policy.record_days} days)")
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (SQLAlchemyError, psycopg.Error):
        print("Postgres is not reachable as thalam_purger: run `make db-up`, `make migrate` and "
              "`make db-roles`", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
