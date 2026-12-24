"""Everything the agent does to Postgres, as thalam_agent (SPEC-003-R9, R10, R11)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from sqlalchemy import Connection, Select, func, insert, select
from sqlalchemy.orm import Session
from thalam_shared import models
from thalam_shared.db import database_url, engine
from thalam_shared.graph import Graph
from thalam_shared.graph_read import load_graph

from thalam_agent.calls import CallRow


@dataclass(frozen=True)
class AuditRow:
    actor: str
    thread: str
    question: str
    lookup: str
    component: str
    version: str
    outcome: str
    verdict: str
    model: str
    screen: str = ""  # the input screen's verdicts: names, scores and counts (SPEC-005-R9)
    ms: int | None = None  # time since the turn began, in milliseconds (SPEC-019-R1)


def read_graph() -> Graph:
    reader = engine("agent").execution_options(isolation_level="REPEATABLE READ",
                                               postgresql_readonly=True)
    with Session(reader) as session, session.begin():
        return load_graph(session)


def release_keys(component: str, version: str) -> list[str]:
    query = (select(models.ReleaseItem.jira_key)
             .join(models.Release, models.Release.id == models.ReleaseItem.release_id)
             .join(models.Component, models.Component.id == models.Release.component_id)
             .where(models.Component.name == component, models.Release.version == version))
    with Session(engine("agent")) as session:
        return list(session.scalars(query))


def insert_audit(connection: Connection, row: AuditRow) -> None:
    # inline(): no RETURNING, which would need SELECT, and the agent may not read audit rows.
    connection.execute(insert(models.AuditEvent).values(**asdict(row)).inline())


def write_audit(row: AuditRow) -> None:
    with engine("agent").begin() as connection:
        insert_audit(connection, row)


def write_call(row: CallRow) -> None:
    # inline(): no RETURNING needed, and a failure here must surface (the cap reads these rows).
    with engine("agent").begin() as connection:
        connection.execute(insert(models.ModelCall).values(**asdict(row)).inline())


def month_spend_query() -> Select[Any]:
    """This UTC month's hosted cost (R6). Failed and unusable replies carry their cost too."""
    month = func.timezone("UTC", func.date_trunc("month", func.timezone("UTC", func.now())))
    return select(func.coalesce(func.sum(models.ModelCall.cost_usd), 0)).where(
        models.ModelCall.provider == "hosted", models.ModelCall.at >= month
    )


def month_spend() -> Decimal:
    """Raises if the spend cannot be read: the cap then treats the month as spent."""
    with Session(engine("agent")) as session:
        return Decimal(session.scalar(month_spend_query()) or 0)


@contextmanager
def checkpointer() -> Iterator[PostgresSaver]:
    url = database_url("agent")
    with psycopg.connect(host=url.host, port=url.port, dbname=url.database, user=url.username,
                         password=url.password, autocommit=True, row_factory=dict_row,
                         prepare_threshold=0, connect_timeout=5,
                         options="-c search_path=agent") as connection:
        yield PostgresSaver(connection)
