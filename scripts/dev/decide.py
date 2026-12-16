#!/usr/bin/env python3
"""`make proposals` and `make decide`: a person's yes or no, as thalam_approver (SPEC-007-R6).

    python scripts/dev/decide.py list [--all]
    python scripts/dev/decide.py decide ID approve|deny [--reason "..."]

The role can read proposals and outcomes and append one decision, so a decision cannot be changed
or removed afterwards and nothing here can execute anything. The OS login is recorded as who
decided: a stand-in until Slack identities arrive in SPEC-008. Time is the database's: whether a
proposal is still open is decided by `now()` in SQL, like the agent and the executor do.
Exit codes: 0 done; 1 not decidable; 2 bad input or a missing setting; 3 Postgres unreachable.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Sequence
from dataclasses import dataclass

import psycopg
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting
from thalam_shared.proposals import clean_reason, expiry_minutes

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


def decide(connection: Connection, number: int, verdict: str, reason: str, user: str,
           minutes: int) -> tuple[bool, str]:
    """(done, one plain line). A proposal that is refused, expired or already decided is not
    decided again, and a second decision is refused by the database's unique key, not appended."""
    if verdict not in ("approve", "deny"):
        return False, "the verdict is approve or deny"
    row = connection.execute(text(f"{SELECT} WHERE p.id = :id"),
                             {"id": number, "minutes": minutes}).first()
    if row is None:
        return False, f"no proposal {number}"
    found = Listed(*row)
    if found.state != "open":
        return False, f"proposal {number} is {found.state}, so it cannot be decided"
    try:
        with connection.begin_nested():
            connection.execute(
                text("INSERT INTO decision (proposal_id, verdict, decided_by, reason)"
                     " VALUES (:id, :verdict, :who, :reason)"),
                {"id": number, "verdict": verdict, "who": user, "reason": clean_reason(reason)})
    except IntegrityError:
        return False, f"proposal {number} was already decided"
    word = "approved" if verdict == "approve" else "denied"
    return True, f"proposal {number} {word}: {found.component} {found.version}"


def main(argv: Sequence[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="decide")
    sub = parser.add_subparsers(dest="command", required=True)
    listed = sub.add_parser("list")
    listed.add_argument("--all", action="store_true")
    chosen = sub.add_parser("decide")
    chosen.add_argument("number", type=int)
    chosen.add_argument("verdict", choices=("approve", "deny"))
    chosen.add_argument("--reason", default="")
    args = parser.parse_args(argv)
    try:
        minutes = expiry_minutes()
        with engine("approver").begin() as connection:
            if args.command == "list":
                rows = listing(connection, minutes, everything=args.all)
                print("\n".join(row.line() for row in rows) or "no open proposals")
                return 0
            done, message = decide(connection, args.number, args.verdict, args.reason,
                                   getpass.getuser(), minutes)
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OperationalError, psycopg.OperationalError):
        print("Postgres is not reachable: run `make db-up`", file=sys.stderr)
        return 3
    except DBAPIError as exc:  # not printed in full: it can hold an address and a statement
        print(f"the database refused: SQLSTATE {getattr(exc.orig, 'sqlstate', None)}",
              file=sys.stderr)
        return 3
    print(message)
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
