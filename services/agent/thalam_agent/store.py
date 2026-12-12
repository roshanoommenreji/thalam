"""Everything the agent does to Postgres, as thalam_agent (SPEC-003-R9, R10, R11)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from sqlalchemy import Connection, insert, select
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


@contextmanager
def checkpointer() -> Iterator[PostgresSaver]:
    url = database_url("agent")
    with psycopg.connect(host=url.host, port=url.port, dbname=url.database, user=url.username,
                         password=url.password, autocommit=True, row_factory=dict_row,
                         prepare_threshold=0, connect_timeout=5,
                         options="-c search_path=agent") as connection:
        yield PostgresSaver(connection)
