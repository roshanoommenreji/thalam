"""Everything the executor does to Postgres, as thalam_executor (SPEC-007-R1, R7).

Time is the database's: whether a proposal is expired is a comparison against `now()` in SQL, so
the agent, the approver and the executor can never disagree because their clocks differ.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from thalam_shared.db import engine
from thalam_shared.graph import Graph
from thalam_shared.graph_read import load_graph

Begin = Callable[[], AbstractContextManager[Connection]]
WATCH_MAX_AGE_MINUTES = 60  # an older watch cannot back a successful close (SPEC-011)


@dataclass(frozen=True)
class Candidate:
    number: int
    component: str
    version: str
    status: str  # pending | refused
    verdict: str  # approve | deny | "" when nobody has decided
    expired: bool  # by the database's clock
    steps: tuple[tuple[str, str], ...]  # (step, result) rows already recorded, oldest first
    seconds_since_failure: int | None  # None when no step has failed
    kind: str = "release_records"  # or release_go | release_no_go (SPEC-009)
    check_verdict: str = ""  # the cited readiness run's verdict, "" when none is cited
    fresh: bool = False  # the run was young enough when the proposal was filed (database clock)
    watch_run_id: int = 0  # for a close: the watch run it cites, 0 otherwise
    watch_verdict: str = ""
    watch_fresh: bool = False  # the watch was young enough when the proposal was filed
    notes_id: int = 0  # for a publish: the notes draft it was filed for, 0 otherwise
    notes_hash: str = ""  # and the hash of that draft's customer lines (SPEC-023-R2)

    def done(self, step: str) -> bool:
        return any(s == step and r in ("done", "already_done") for s, r in self.steps)

    def has(self, step: str, result: str) -> bool:
        return (step, result) in self.steps


def begin_executor() -> AbstractContextManager[Connection]:
    return engine("executor").begin()


@contextmanager
def read_graph() -> Iterator[Graph]:
    reader = engine("executor").execution_options(isolation_level="REPEATABLE READ",
                                                  postgresql_readonly=True)
    with Session(reader) as session, session.begin():
        yield load_graph(session)


# Proposals that have no outcome yet and are worth looking at: refused ones (to record them), any
# decided one, and any that has run out of time. A proposal still waiting for its decision, inside
# its window, is left alone.
CANDIDATES = text("""
    SELECT p.id, p.component, p.version, p.status, coalesce(d.verdict, ''),
           p.at <= now() - make_interval(mins => :minutes) AS expired,
           p.kind, coalesce(cr.verdict, ''),
           coalesce(p.at - cr.at <= make_interval(mins => :max_age), false) AS fresh,
           coalesce(p.watch_run_id, 0), coalesce(w.verdict, ''),
           coalesce(p.at - w.at <= make_interval(mins => :watch_age), false) AS watch_fresh,
           coalesce(p.notes_id, 0), coalesce(p.notes_hash, '')
    FROM proposal p
    LEFT JOIN decision d ON d.proposal_id = p.id
    LEFT JOIN check_run cr ON cr.id = p.check_run_id
    LEFT JOIN watch_run w ON w.id = p.watch_run_id
    WHERE NOT EXISTS (SELECT 1 FROM outcome o WHERE o.proposal_id = p.id)
      AND (p.status = 'refused' OR d.verdict IS NOT NULL
           OR p.at <= now() - make_interval(mins => :minutes))
    ORDER BY p.id
""")
STEPS = text("""
    SELECT proposal_id, step, result, round(extract(epoch FROM now() - at))::int
    FROM execution WHERE proposal_id = ANY(:ids) ORDER BY id
""")


def candidates(connection: Connection, minutes: int, max_age: int = 60) -> list[Candidate]:
    rows = connection.execute(CANDIDATES, {"minutes": minutes, "max_age": max_age,
                                           "watch_age": WATCH_MAX_AGE_MINUTES}).all()
    steps: dict[int, list[tuple[str, str]]] = {row[0]: [] for row in rows}
    failed: dict[int, int] = {}
    if rows:
        for number, step, result, age in connection.execute(
                STEPS, {"ids": [row[0] for row in rows]}):
            steps[number].append((step, result))
            # Oldest first, so the last row decides: a failure is only "recent" if it is the
            # newest thing that happened to this proposal.
            if result == "failed":
                failed[number] = age
            else:
                failed.pop(number, None)
    return [Candidate(row[0], row[1], row[2], row[3], row[4], bool(row[5]),
                      tuple(steps[row[0]]), failed.get(row[0]), row[6], row[7], bool(row[8]),
                      row[9], row[10], bool(row[11]), row[12], row[13])
            for row in rows]


def record_execution(connection: Connection, number: int, step: str, result: str,
                     detail: str) -> None:
    connection.execute(
        text("INSERT INTO execution (proposal_id, step, result, detail)"
             " VALUES (:id, :step, :result, :detail)"),
        {"id": number, "step": step, "result": result, "detail": detail})


def record_released(connection: Connection, component: str, version: str) -> None:
    """The release's last state, after a healthy close (SPEC-011-R11). Once only."""
    connection.execute(text(
        "INSERT INTO release_event (release_id, kind, state, at, source)"
        " SELECT r.id, 'state', 'released', clock_timestamp(), 'runtime' FROM release r"
        " JOIN component c ON c.id = r.component_id WHERE c.name = :c AND r.version = :v"
        " AND NOT EXISTS (SELECT 1 FROM release_event e WHERE e.release_id = r.id"
        "                 AND e.state = 'released')"), {"c": component, "v": version})


def record_outcome(connection: Connection, number: int, result: str) -> None:
    connection.execute(text("INSERT INTO outcome (proposal_id, result) VALUES (:id, :result)"),
                       {"id": number, "result": result})


@dataclass(frozen=True)
class Draft:
    """A stored notes draft as the executor sees it at the moment of writing (SPEC-023-R2)."""

    customer: tuple[str, ...]  # the customer lines, in order
    template_used: bool  # the model did not write the draft, or a customer line is a template
    fresh: bool  # young enough, by the database's clock
    same_release: bool  # the draft belongs to the proposal's own release


DRAFT = text("""
    SELECT n.drafted_by, (n.at > now() - make_interval(mins => :max)) AS fresh,
           (k.name = :c AND r.version = :v) AS same
    FROM release_notes n JOIN release r ON r.id = n.release_id
    JOIN component k ON k.id = r.component_id WHERE n.id = :i
""")
DRAFT_LINES = text("""
    SELECT text, fallback FROM release_note_line
    WHERE notes_id = :i AND audience = 'customer' ORDER BY position
""")


def read_draft(connection: Connection, notes_id: int, component: str, version: str,
               max_age: int) -> Draft | None:
    """The draft's customer lines as they are now, or None when there is no such draft."""
    head = connection.execute(DRAFT, {"i": notes_id, "c": component, "v": version,
                                      "max": max_age}).first()
    if head is None:
        return None
    lines = connection.execute(DRAFT_LINES, {"i": notes_id}).all()
    return Draft(tuple(str(row[0]) for row in lines),
                 head[0] == "template" or any(bool(row[1]) for row in lines),
                 bool(head[1]), bool(head[2]))
