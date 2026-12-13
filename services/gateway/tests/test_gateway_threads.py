# covers: SPEC-005-R4
from __future__ import annotations

import json
import threading
from datetime import date
from pathlib import Path
from typing import Any

from gateway_world import MY_OID, ORIGIN, World
from langgraph.checkpoint.memory import InMemorySaver
from thalam_agent.chat import thread_id
from thalam_agent.fakes import FakeModel, open_screen, release_keys_from
from thalam_agent.flow import Deps, build
from thalam_agent.jira import FileJira
from thalam_collector.company import read_company, to_graph
from thalam_gateway.app import AskBody, events
from thalam_gateway.turn import make_run_turn

ROOT = Path(__file__).resolve().parents[3]
COMPANY = read_company(ROOT / "evals" / "company")
PICK = json.dumps({"lookup": "upstream", "component": "cart-api", "version": ""})
NONE = json.dumps({"lookup": "none", "component": "", "version": ""})
SUMMARY = json.dumps({"summary": "ok"})


def test_the_turn_gets_the_signed_in_oid_never_a_name_the_client_sent(world: World) -> None:
    client, csrf = world.sign_in()
    client.post("/api/ask", json={"question": "hi", "thread": "web", "user": "admin"},
                headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
    assert world.turns[0][0] == MY_OID


def test_two_users_in_one_named_thread_get_different_thread_ids() -> None:
    assert thread_id("oid-a", "web") != thread_id("oid-b", "web")


def test_user_b_cannot_see_user_a_history_and_the_audit_actor_is_the_oid() -> None:
    first = "what does cart-api depend on?"
    seen: dict[str, list[tuple[str, str]]] = {"a": [], "b": []}
    replies = {"a": iter([PICK, SUMMARY]), "b": iter([NONE])}
    who = ["a"]

    def script(system: str, user: str) -> str:
        seen[who[0]].append((system, user))
        return next(replies[who[0]])

    model = FakeModel(script)
    deps = Deps(model, lambda: to_graph(COMPANY), release_keys_from(COMPANY),
                FileJira(ROOT / "evals" / "company" / "jira" / "search.json"), date(2026, 12, 11))
    rows: list[Any] = []
    run = make_run_turn(build(deps, InMemorySaver()), open_screen(), rows.append, "fake",
                        threading.Lock())
    list(events(run, "oid-a", AskBody(question=first), lambda t: None))
    who[0] = "b"
    list(events(run, "oid-b", AskBody(question="and downstream?"), lambda t: None))
    assert seen["b"] and all("cart-api depend" not in user for _, user in seen["b"])
    assert any("cart-api depend" in user for _, user in seen["a"])
    assert {row.actor for row in rows} == {"oid-a", "oid-b"}
