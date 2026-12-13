# covers: SPEC-003-R9
from __future__ import annotations

import json
import os
import uuid
from datetime import date

import psycopg
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import Engine, text
from thalam_agent import store
from thalam_agent.chat import thread_id
from thalam_agent.fakes import FakeModel
from thalam_agent.fakes import ask_open as ask
from thalam_agent.flow import Deps, build
from thalam_shared.env import MissingSetting
from thalam_shared.graph import make_graph

EMPTY = make_graph([], [], [])
NONE = json.dumps({"lookup": "none", "component": "", "version": ""})


def turn(saver, model, question: str, user: str = "u", thread: str = "t") -> None:  # type: ignore[no-untyped-def]
    app = build(Deps(model, lambda: EMPTY, lambda c, v: [], None,  # type: ignore[arg-type]
                     date(2026, 12, 11)), saver)
    ask(app, question, user=user, thread=thread, model_name="fake", audit=lambda row: None,
        show=lambda text: None)


def test_a_thread_remembers_and_another_user_does_not_see_it() -> None:
    saver, model = InMemorySaver(), FakeModel(lambda system, user: NONE)
    turn(saver, model, "first question")
    turn(saver, model, "second question")
    turn(saver, model, "third question", user="someone-else")
    assert "first question" in model.calls[1][1]
    assert "first question" not in model.calls[2][1]


@pytest.mark.parametrize("bad", ["a:b", "", "x" * 41, "../t", ".hidden"])
def test_a_thread_name_cannot_reach_into_another_users(bad: str) -> None:
    with pytest.raises(ValueError):
        thread_id("u", bad)


def test_a_user_name_with_a_colon_is_refused_so_two_users_never_share_a_key() -> None:
    with pytest.raises(ValueError):
        thread_id("a:b", "c")
    assert thread_id("a_b", "c") == "a_b:c"


def test_a_thread_survives_in_postgres(migrated_engine: Engine) -> None:
    name = uuid.uuid4().hex
    model = FakeModel(lambda system, user: NONE)
    try:
        with store.checkpointer() as saver:
            turn(saver, model, "kept question", thread=name)
        with store.checkpointer() as saver:
            turn(saver, model, "later question", thread=name)
    except (psycopg.OperationalError, MissingSetting) as exc:
        if os.environ.get("THALAM_REQUIRE_DB") == "1":
            raise
        pytest.skip(f"cannot log in as thalam_agent: {type(exc).__name__}")
    finally:
        with migrated_engine.begin() as connection:
            for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
                connection.execute(text(f"DELETE FROM agent.{table} WHERE thread_id = :t"),
                                   {"t": f"u:{name}"})
    assert "kept question" in model.calls[1][1]
