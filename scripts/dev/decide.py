#!/usr/bin/env python3
"""`make proposals` and `make decide`: a person's yes or no, as thalam_approver (SPEC-007-R6).

    python scripts/dev/decide.py list [--all]
    python scripts/dev/decide.py decide ID approve|deny [--reason "..."]

The rules live in `thalam_shared.decisions`, shared with the Slack approver, so a decision made
here and one made by a click follow one code path. The OS login is recorded as who decided, and
four-eyes applies: the login that filed a proposal cannot decide it, unless APPROVAL_FOUR_EYES=off
and THALAM_ENV is local (SPEC-008-R4). Time is the database's.
Exit codes: 0 done; 1 not decidable; 2 bad input or a missing setting; 3 Postgres unreachable.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Sequence

import psycopg
from sqlalchemy.exc import DBAPIError, OperationalError
from thalam_shared.approval import four_eyes_note, four_eyes_on
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.decisions import SELECT, STATE, Listed, decide, listing
from thalam_shared.env import MissingSetting, setting
from thalam_shared.proposals import expiry_minutes

__all__ = ["SELECT", "STATE", "Listed", "decide", "listing", "main"]


def _optional(name: str) -> str:
    try:
        return setting(name)
    except MissingSetting:
        return ""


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
        wanted, where = _optional("APPROVAL_FOUR_EYES"), _optional("THALAM_ENV")
        note = four_eyes_note(setting=wanted, env=where)
        if note:
            print(note, file=sys.stderr)
        with engine("approver").begin() as connection:
            if args.command == "list":
                rows = listing(connection, minutes, everything=args.all)
                print("\n".join(row.line() for row in rows) or "no open proposals")
                return 0
            done, message = decide(connection, args.number, args.verdict, args.reason,
                                   getpass.getuser(), minutes,
                                   four_eyes=four_eyes_on(setting=wanted, env=where))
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
