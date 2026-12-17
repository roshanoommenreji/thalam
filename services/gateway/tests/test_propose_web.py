"""The web chat files a proposal under the signed-in person and pauses (SPEC-008-R9, R11)."""
# covers: SPEC-008-R9, SPEC-008-R11

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from threading import Lock
from typing import Any

import pytest
from gateway_world import ME, MY_OID, ORIGIN, OTHER, World, make_world
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from thalam_agent import flow
from thalam_agent.chat import thread_id
from thalam_agent.fakes import FakeModel, open_screen
from thalam_agent.flow import Deps, build
from thalam_agent.lookups import run as real_run
from thalam_agent.proposals import PostgresProposals
from thalam_gateway.turn import make_read_notice, make_run_turn
from thalam_shared.graph import Component, Release, make_graph
from thalam_shared.outcomes import notice
from thalam_shared.policy import Verdict

Switch = Callable[[str | None], Session]
TODAY = date(2026, 12, 11)
GRAPH = make_graph([Component("payments-gw", "team-a")], [],
                   [Release("payments-gw", "3.3.0", "ready",
                            (date(2026, 12, 15), date(2026, 12, 15)))], [])
PICK = json.dumps({"lookup": "propose_release", "component": "payments-gw", "version": "3.3.0"})
SUMMARY = json.dumps({"summary": "A proposal is filed."})
HEADERS = {"Origin": ORIGIN}


def build_world(tmp_path: Path, db: Session, as_role: Switch, monkeypatch: pytest.MonkeyPatch,
                allowed: frozenset[str] | None = None) -> tuple[World, Any]:
    def run_with_policy(*args: Any, **kwargs: Any) -> Any:
        kwargs["classify"] = lambda *a, **k: Verdict(klass="ask", reason="")
        return real_run(*args, **kwargs)

    monkeypatch.setattr(flow, "run", run_with_policy)

    @contextmanager
    def transaction() -> Iterator[Connection]:
        yield db.connection()

    model = FakeModel(lambda system, user: SUMMARY if "Facts:" in user else PICK)
    deps = Deps(model, lambda: GRAPH, lambda c, v: [], None, TODAY,  # type: ignore[arg-type]
                proposals=PostgresProposals(240, transaction))
    graph, lock = build(deps, InMemorySaver()), Lock()
    run = make_run_turn(graph, open_screen(), lambda row: None, "fake", lock)
    as_role("thalam_agent")
    world = make_world(tmp_path, allowed=allowed, real_run=run,
                       read_notice=make_read_notice(graph, lock))
    return world, graph


def ask(client: Any, csrf: str, question: str = "file a proposal for payments-gw 3.3.0",
        thread: str = "web") -> str:
    reply = client.post("/api/ask", json={"question": question, "thread": thread},
                        headers={**HEADERS, "X-CSRF-Token": csrf})
    assert reply.status_code == 200
    return str(reply.text)


def rows(db: Session, as_role: Switch) -> list[tuple[str, str]]:
    as_role(None)
    found = [(who, thread) for who, thread in db.execute(
        text("SELECT filed_by, thread FROM proposal ORDER BY id"))]
    as_role("thalam_agent")
    return found


def test_a_web_question_files_under_the_signed_in_account_and_pauses(
        tmp_path: Path, db: Session, as_role: Switch, monkeypatch: pytest.MonkeyPatch) -> None:
    world, graph = build_world(tmp_path, db, as_role, monkeypatch)
    client, csrf = world.sign_in()
    body = ask(client, csrf)
    assert rows(db, as_role) == [(MY_OID, "web")]
    assert "event: waiting" in body and '"proposal"' in body and body.rstrip().endswith("data: {}")
    config: Any = {"configurable": {"thread_id": thread_id(MY_OID, "web")}}
    assert graph.get_state(config).next == ("wait",)


def _number(db: Session, as_role: Switch) -> int:
    as_role(None)
    number: int = db.execute(text("SELECT max(id) FROM proposal")).scalar_one()
    as_role("thalam_agent")
    return number


def test_the_notice_is_empty_while_waiting_then_the_fixed_words_after_a_resume(
        tmp_path: Path, db: Session, as_role: Switch, monkeypatch: pytest.MonkeyPatch) -> None:
    world, graph = build_world(tmp_path, db, as_role, monkeypatch)
    client, csrf = world.sign_in()
    ask(client, csrf)
    assert client.get("/api/thread/web/notice").json() == {"text": ""}
    config: Any = {"configurable": {"thread_id": thread_id(MY_OID, "web")}}
    graph.invoke(Command(resume="done"), config)
    expected = notice("done", "payments-gw", "3.3.0", _number(db, as_role))
    assert client.get("/api/thread/web/notice").json() == {"text": expected}


def test_another_signed_in_person_sees_nothing_of_that_thread(
        tmp_path: Path, db: Session, as_role: Switch, monkeypatch: pytest.MonkeyPatch) -> None:
    world, graph = build_world(tmp_path, db, as_role, monkeypatch,
                               allowed=frozenset({ME, OTHER}))
    me, csrf = world.sign_in()
    ask(me, csrf)
    config: Any = {"configurable": {"thread_id": thread_id(MY_OID, "web")}}
    graph.invoke(Command(resume="done"), config)
    other, _ = world.sign_in(oid="22222222-aaaa-bbbb-cccc-ddddeeeeffff", email=OTHER)
    assert other.get("/api/thread/web/notice").json() == {"text": ""}


def test_signed_out_is_401_and_a_bad_thread_name_is_404(
        tmp_path: Path, db: Session, as_role: Switch, monkeypatch: pytest.MonkeyPatch) -> None:
    world, _ = build_world(tmp_path, db, as_role, monkeypatch)
    assert world.client.get("/api/thread/web/notice").status_code == 401
    client, _csrf = world.sign_in()
    assert client.get("/api/thread/bad name!/notice").status_code == 404
    assert client.get("/api/thread/.hidden/notice").status_code == 404
