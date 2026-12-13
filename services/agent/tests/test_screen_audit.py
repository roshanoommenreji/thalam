# covers: SPEC-005-R9, SPEC-005-R4
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session
from thalam_agent.store import AuditRow, insert_audit


def test_the_audit_row_keeps_the_screen_verdicts_and_the_user(db: Session) -> None:
    row = AuditRow("aaaaaaaa-aaaa-bbbb-cccc-dddddddddddd", "web", "what ships?", "none", "", "",
                   "refused", "blocked: topic", "m", "pii:ok; injection:ok 0.01; topic:block 0.10")
    insert_audit(db.connection(), row)
    got = db.execute(text("select actor, screen from audit_event order by id desc limit 1")).one()
    assert got.actor.startswith("aaaaaaaa") and got.screen.startswith("pii:ok")
