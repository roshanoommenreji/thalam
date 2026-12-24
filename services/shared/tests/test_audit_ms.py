# covers: SPEC-019-R1
from __future__ import annotations

import json
from datetime import date

from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import text
from sqlalchemy.orm import Session
from thalam_agent.fakes import FakeModel
from thalam_agent.fakes import ask_open as ask
from thalam_agent.flow import Deps, build
from thalam_agent.store import AuditRow, insert_audit
from thalam_shared.graph import make_graph

NONE = json.dumps({"lookup": "none", "component": "", "version": ""})
RELEASES = json.dumps({"lookup": "releases", "component": "", "version": ""})
SUMMARY = json.dumps({"summary": "nothing is in flight."})


def _app(model: FakeModel):  # type: ignore[no-untyped-def]
    return build(Deps(model, lambda: make_graph([], [], []), lambda c, v: [], None,  # type: ignore[arg-type]
                      date(2026, 12, 11)), InMemorySaver())


class Ticking:
    """A clock that moves 2.5 seconds each time it is read."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 2.5
        return self.now


def test_a_turn_records_its_duration(db: Session) -> None:
    rows: list[AuditRow] = []
    ask(_app(FakeModel([RELEASES, SUMMARY])), "what is going out?", user="u", thread="t",
        model_name="fake", audit=rows.append, show=lambda text: None, clock=Ticking())
    assert len(rows) == 2
    assert all(r.ms is not None and r.ms > 0 for r in rows)
    assert rows[1].ms > rows[0].ms  # type: ignore[operator]  # the summary row came later

    # it reaches the table; and a row written without it reads as unknown, never as zero
    insert_audit(db.connection(), rows[1])
    db.execute(text("INSERT INTO audit_event (actor, thread, question, lookup, component, version,"
                    " outcome, verdict, model) VALUES ('o', 't', 'q', 'none', '', '', 'refused',"
                    " 'x', 'm')"))
    found = db.execute(text("SELECT ms FROM audit_event ORDER BY id")).scalars().all()
    assert found[0] == rows[1].ms and found[1] is None
