#!/usr/bin/env python3
"""Create or update the six application roles (SPEC-002-R3, SPEC-003-R10, SPEC-007-R2, SPEC-009-R2):
`make db-roles`, which also creates LangGraph's checkpoint tables in schema `agent`.

Runs scripts/ops/db-roles.sql as the owner. THALAM_LOADER_PASSWORD, THALAM_READER_PASSWORD,
THALAM_AGENT_PASSWORD, THALAM_APPROVER_PASSWORD, THALAM_EXECUTOR_PASSWORD and
THALAM_CHECKER_PASSWORD come from the environment, then .env. What is guaranteed about them:
  - the plaintext never leaves this process: libpq computes each SCRAM-SHA-256 verifier here, and
    only the verifier is sent, as a bound parameter, and put in the statements the server logs;
  - the script keeps statement text out of the errors it raises (see db-roles.sql);
  - main() prints the error's class, its SQLSTATE and Postgres's primary message, which never
    includes the statement, and no traceback.
"""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError, OperationalError
from thalam_shared.db import database_url, engine
from thalam_shared.env import MissingSetting, setting

SQL = Path(__file__).with_name("db-roles.sql")


def apply(connection: Connection, loader_password: str, reader_password: str,
          agent_password: str, approver_password: str, executor_password: str,
          checker_password: str, noter_password: str, watcher_password: str,
          purger_password: str) -> None:
    """Run the roles script inside the caller's transaction (tests roll it back)."""
    raw = connection.connection.driver_connection
    if raw is None:
        raise RuntimeError("no DBAPI connection")
    for name, value in (("loader", loader_password), ("reader", reader_password),
                        ("agent", agent_password),
                        ("approver", approver_password), ("executor", executor_password),
                        ("checker", checker_password), ("noter", noter_password),
                        ("watcher", watcher_password), ("purger", purger_password)):
        # Computed here: the server, and so its log, only ever sees the verifier.
        verifier = raw.pgconn.encrypt_password(
            value.encode(), f"thalam_{name}".encode(), b"scram-sha-256").decode()
        # is_local=true: the setting lasts for this transaction only.
        connection.execute(text(f"SELECT set_config('thalam.{name}_verifier', :v, true)"),
                           {"v": verifier})
    # No parameters, so psycopg sends the script as is: several statements, % signs untouched.
    with raw.cursor() as cursor:
        cursor.execute(SQL.read_text(encoding="utf-8"))


def checkpoint_tables() -> None:
    """LangGraph's own tables, in schema `agent`, owned by the owner. Safe to repeat.

    Outside any transaction: LangGraph builds its indexes CONCURRENTLY, which Postgres refuses
    inside one. The connection's search_path decides which schema it writes to."""
    url = database_url("owner")
    with psycopg.connect(host=url.host, port=url.port, dbname=url.database, user=url.username,
                         password=url.password, autocommit=True, row_factory=dict_row,
                         connect_timeout=5, options="-c search_path=agent") as connection:
        PostgresSaver(connection).setup()


def main() -> int:
    try:
        loader = setting("THALAM_LOADER_PASSWORD")
        reader = setting("THALAM_READER_PASSWORD")
        agent = setting("THALAM_AGENT_PASSWORD")
        approver = setting("THALAM_APPROVER_PASSWORD")
        executor = setting("THALAM_EXECUTOR_PASSWORD")
        checker = setting("THALAM_CHECKER_PASSWORD")
        noter = setting("THALAM_NOTER_PASSWORD")
        watcher = setting("THALAM_WATCHER_PASSWORD")
        purger = setting("THALAM_PURGER_PASSWORD")
        owner = engine("owner")
        checkpoint_tables()  # before the grants: a GRANT reaches only tables that exist
        with owner.begin() as connection:
            apply(connection, loader, reader, agent, approver, executor, checker, noter, watcher,
                  purger)
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except (OperationalError, psycopg.OperationalError):
        print("Postgres is not reachable: run `make db-up`, then `make migrate`", file=sys.stderr)
        return 1
    except (DBAPIError, psycopg.Error) as exc:
        # Not str(exc): that carries CONTEXT, which can hold SQL text. message_primary never does.
        original = exc.orig if isinstance(exc, DBAPIError) else exc
        state = getattr(original, "sqlstate", None)
        diag = getattr(original, "diag", None)
        message = (diag.message_primary if diag is not None else None) or ""
        hint = ": run `make migrate` first" if state == "42P01" else ""
        print(f"db-roles failed: {type(original).__name__}, SQLSTATE {state}{hint}"
              f"{': ' + message if message else ''}", file=sys.stderr)
        return 1
    print("roles ready: thalam_loader, thalam_reader, thalam_agent, thalam_approver,"
          " thalam_executor, thalam_checker, thalam_noter,"
          " thalam_watcher, thalam_purger")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
