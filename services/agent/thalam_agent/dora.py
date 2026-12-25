"""The agent reads DORA's metrics from stored history, and changes nothing (SPEC-022-R7).

The figures are computed by `thalam_shared.dora` from rows the agent's role may SELECT and nothing
more. What reaches the chat is numbers and team names the code made (rule 4).
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from thalam_shared.db import engine
from thalam_shared.dora import TeamDora, compute, read_histories


class DoraUnavailable(Exception):
    """The stored history could not be read."""


class DoraSource(Protocol):
    def read(self) -> list[TeamDora]: ...


def _agent_connection() -> AbstractContextManager[Connection]:
    return engine("agent").connect()


class PostgresDora:
    def __init__(self, connect: Callable[[], AbstractContextManager[Connection]]
                 = _agent_connection) -> None:
        self._connect = connect

    def read(self) -> list[TeamDora]:
        try:
            with self._connect() as connection:
                connection.execution_options(isolation_level="REPEATABLE READ")
                with Session(bind=connection) as session:
                    return compute(read_histories(session), datetime.now(UTC))
        except SQLAlchemyError as exc:
            raise DoraUnavailable from exc
