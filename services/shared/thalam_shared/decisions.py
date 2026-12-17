"""One way to decide a proposal, for `make decide` and for the Slack approver (SPEC-007-R6,
SPEC-008-R4, R6).

Both callers act as `thalam_approver`: the role can read proposals and outcomes and append one
decision, so a decision cannot be changed or removed afterwards, and nothing here can execute
anything. Time is the database's: whether a proposal is still open is decided by `now()` in SQL,
like the agent and the executor do, so expiry holds even when the approver is not running.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from thalam_shared.approval import FOUR_EYES_OFF
from thalam_shared.proposals import MAX_REASON, clean_reason

# One CASE says what state a proposal is in, from the rows that exist. Nothing is ever updated.
STATE = """
    CASE
      WHEN p.status = 'refused' THEN 'refused'
      WHEN o.result IS NOT NULL THEN 'outcome: ' || o.result
      WHEN d.verdict = 'approve' THEN 'approved'
      WHEN d.verdict = 'deny' THEN 'denied'
      WHEN p.at <= now() - make_interval(mins => :minutes) THEN 'expired'
      ELSE 'open'
    END
"""
SELECT = f"""
    SELECT p.id, p.component, p.version, p.policy_class, p.reason, p.filed_by,
           round(extract(epoch FROM now() - p.at) / 60)::int AS age_minutes,
           {STATE} AS state
    FROM proposal p
    LEFT JOIN decision d ON d.proposal_id = p.id
    LEFT JOIN outcome o ON o.proposal_id = p.id
"""


@dataclass(frozen=True)
class Listed:
    number: int
    component: str
    version: str
    policy_class: str
    reason: str
    filed_by: str
    age_minutes: int
    state: str

    def line(self) -> str:
        why = f" ({self.reason})" if self.reason else ""
        return (f"{self.number:>4}  {self.state:<18} {self.component} {self.version}"
                f" · policy {self.policy_class}{why} · by {self.filed_by}"
                f" · {self.age_minutes} min ago")


def listing(connection: Connection, minutes: int, *, everything: bool = False) -> list[Listed]:
    where = "" if everything else f"WHERE ({STATE}) = 'open'"
    rows = connection.execute(text(f"{SELECT} {where} ORDER BY p.id DESC LIMIT 50"),
                              {"minutes": minutes})
    return [Listed(*row) for row in rows]


def _reason(given: str, note: bool) -> str:
    """The stored reason. With the four-eyes note, the note always survives the length cap."""
    cleaned = clean_reason(given)
    if not note:
        return cleaned
    if not cleaned:
        return FOUR_EYES_OFF
    suffix = f"; {FOUR_EYES_OFF}"
    return cleaned[:MAX_REASON - len(suffix)].rstrip() + suffix


@dataclass(frozen=True)
class Attempt:
    """What came of trying to decide. `status` is one of: done, four_eyes (the filer tried),
    closed (refused by policy, expired, or already has an outcome), already (decided meanwhile),
    missing (no such proposal), bad (not approve or deny)."""

    status: str
    message: str
    component: str = ""
    version: str = ""


def attempt(connection: Connection, number: int, verdict: str, reason: str, user: str,
            minutes: int, *, four_eyes: bool = True,
            same_as: frozenset[str] = frozenset()) -> Attempt:
    """Decide a proposal if it may be decided, and say what happened. A proposal that is refused,
    expired or already decided is not decided again, and a second decision is refused by the
    database's unique key, not appended.

    `user` is the identity string `proposal.filed_by` uses for a person. With `four_eyes` on, the
    person named there cannot decide it; with it off they can, and the stored reason says so.
    `same_as` holds the other identity strings of that same person, so the chat's account id and
    the terminal's login count as one."""
    if verdict not in ("approve", "deny"):
        return Attempt("bad", "the verdict is approve or deny")
    row = connection.execute(text(f"{SELECT} WHERE p.id = :id"),
                             {"id": number, "minutes": minutes}).first()
    if row is None:
        return Attempt("missing", f"no proposal {number}")
    found = Listed(*row)
    seen = {"component": found.component, "version": found.version}
    if found.state != "open":
        return Attempt("closed", f"proposal {number} is {found.state}, so it cannot be decided",
                       **seen)
    same_person = user == found.filed_by or found.filed_by in same_as
    if four_eyes and same_person:
        return Attempt("four_eyes", f"proposal {number} was filed by you: someone else must "
                       "decide it (four-eyes)", **seen)
    try:
        with connection.begin_nested():
            connection.execute(
                text("INSERT INTO decision (proposal_id, verdict, decided_by, reason)"
                     " VALUES (:id, :verdict, :who, :reason)"),
                {"id": number, "verdict": verdict, "who": user,
                 "reason": _reason(reason, note=same_person and not four_eyes)})
    except IntegrityError:
        return Attempt("already", f"proposal {number} was already decided", **seen)
    word = "approved" if verdict == "approve" else "denied"
    return Attempt("done", f"proposal {number} {word}: {found.component} {found.version}", **seen)


def decide(connection: Connection, number: int, verdict: str, reason: str, user: str,
           minutes: int, *, four_eyes: bool = True) -> tuple[bool, str]:
    """(done, one plain line): `attempt` for callers that only need to print the result."""
    result = attempt(connection, number, verdict, reason, user, minutes, four_eyes=four_eyes)
    return result.status == "done", result.message
