"""Four-eyes covers a publish-notes proposal like any other: the filer cannot decide it, and the
refusal is on record (SPEC-023-R6)."""
# covers: SPEC-023-R6

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session
from thalam_shared import decisions
from thalam_shared.proposals import notes_hash

Switch = Callable[[str | None], Session]


def _file_publish(db: Session, filed_by: str) -> int:
    db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                    " VALUES ('payments-gw', 't', 'service', 'production', '')"))
    db.execute(text("INSERT INTO release (component_id, version)"
                    " SELECT id, '3.3.0' FROM component"))
    notes = db.execute(text(
        "INSERT INTO release_notes (release_id, source_jira, source_prs, drafted_by, lines_total,"
        " lines_fallback, requested_by) SELECT id, 'stored', 'seeded', 'model', 1, 0, 'x'"
        " FROM release RETURNING id")).scalar_one()
    number: int = db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, notes_id, notes_hash) VALUES ('publish_notes',"
        " 'payments-gw', '3.3.0', 'publish_notes:payments-gw@3.3.0:notes1', :by, 't1', 'ask',"
        " '', 'pending', :n, :h) RETURNING id"),
        {"by": filed_by, "n": notes, "h": notes_hash(["a"])}).scalar_one()
    return number


def test_the_filer_cannot_decide_a_publish_notes_proposal(db: Session, as_role: Switch) -> None:
    number = _file_publish(db, "bob")
    connection = as_role("thalam_approver").connection()
    done, message = decisions.decide(connection, number, "approve", "", "bob", 240)
    assert done is False and "four-eyes" in message
    done, _ = decisions.decide(connection, number, "approve", "", "priya", 240)
    assert done is True
    rows = as_role(None).execute(text("SELECT verdict, decided_by FROM decision WHERE proposal_id"
                                      " = :p"), {"p": number}).all()
    assert [(v, who) for v, who in rows] == [("approve", "priya")]
