"""The approver's database reads and its one write, as `thalam_approver` (SPEC-008-R1, R2).

It reads proposals, decisions, outcomes and its own notices, and appends notices. Time is the
database's: an age comes from `now()` in SQL, so the approver and `make decide` agree on what is
open even if their clocks differ.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

# Proposals filed inside the window and still `pending` (a refused one is never carded). The age is
# floored, so 14.6 minutes is not yet 15. The window is the expiry plus an hour, so the final edit
# for something decided late is still seen, and old history is never walked.
OPEN_WORK = text("""
    SELECT p.id, p.component, p.version, p.policy_class, p.filed_by,
           floor(extract(epoch FROM now() - p.at) / 60)::int AS age,
           d.verdict, d.decided_by, o.result, p.kind, p.check_run_id,
           floor(extract(epoch FROM p.at - cr.at) / 60)::int AS run_age,
           (SELECT count(*) FROM check_result x WHERE x.check_run_id = p.check_run_id
              AND x.severity = 'blocking' AND x.result <> 'pass') AS blocking,
           COALESCE(array_agg(n.kind) FILTER (WHERE n.kind IS NOT NULL), '{}') AS sent,
           max(n.message_ts) FILTER (WHERE n.kind = 'card') AS card_ts,
           max(n.channel) FILTER (WHERE n.kind = 'card') AS card_channel
    FROM proposal p
    LEFT JOIN decision d ON d.proposal_id = p.id
    LEFT JOIN outcome o ON o.proposal_id = p.id
    LEFT JOIN check_run cr ON cr.id = p.check_run_id
    LEFT JOIN approval_notice n ON n.proposal_id = p.id
    WHERE p.status = 'pending' AND p.at > now() - make_interval(mins => :window)
    GROUP BY p.id, d.verdict, d.decided_by, o.result, cr.at
    ORDER BY p.id
""")


@dataclass(frozen=True)
class Work:
    number: int
    component: str
    version: str
    policy_class: str
    filed_by: str
    age: int
    verdict: str | None
    decided_by: str | None
    outcome: str | None
    sent: frozenset[str]
    card_ts: str | None
    card_channel: str | None
    kind: str = "release_records"
    check_run_id: int | None = None
    run_age: int | None = None  # minutes between the run and the filing
    blocking: int = 0  # blocking checks that did not pass in that run


def open_work(connection: Connection, expire_minutes: int) -> list[Work]:
    rows = connection.execute(OPEN_WORK, {"window": expire_minutes + 60})
    return [Work(r.id, r.component, r.version, r.policy_class, r.filed_by, r.age, r.verdict,
                 r.decided_by, r.result, frozenset(r.sent), r.card_ts, r.card_channel, r.kind,
                 r.check_run_id, r.run_age, int(r.blocking)) for r in rows]


def record_notice(connection: Connection, number: int, kind: str, channel: str, ts: str) -> bool:
    """Append one notice. False when that kind was already recorded for the proposal (another
    approver got there first): the unique key, not this code, is what stops a second one."""
    try:
        with connection.begin_nested():
            connection.execute(
                text("INSERT INTO approval_notice (proposal_id, kind, channel, message_ts)"
                     " VALUES (:p, :k, :c, :t)"),
                {"p": number, "k": kind, "c": channel, "t": ts})
    except IntegrityError:
        return False
    return True


def card_for(connection: Connection, number: int) -> tuple[str, str, str, str, str] | None:
    """(component, version, channel, card time, kind) for a proposal that has a card, from our own
    records. A click never says which message to edit: the database does."""
    row = connection.execute(
        text("SELECT p.component, p.version, n.channel, n.message_ts, p.kind FROM proposal p"
             " JOIN approval_notice n ON n.proposal_id = p.id AND n.kind = 'card'"
             " WHERE p.id = :p"), {"p": number}).first()
    return None if row is None else (row[0], row[1], row[2], row[3], row[4])


def record_refusal(connection: Connection, slack_id: str, number: int, action: str,
                   why: str) -> None:
    """Leave an audit row for a click that was refused. Every word is fixed here; the Slack user
    ID is the one thing from outside, and the caller has already matched it to a pattern."""
    connection.execute(
        text("INSERT INTO audit_event (actor, thread, question, lookup, component, version,"
             " outcome, verdict, model, screen) VALUES (:actor, 'slack', :question,"
             " 'approval_click', '', '', 'refused', :why, 'none', '')"),
        {"actor": slack_id, "question": f"{action} proposal {number}", "why": why})
