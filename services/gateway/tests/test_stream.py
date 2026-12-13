# covers: SPEC-005-R11
from __future__ import annotations

import json
import threading
from datetime import date
from pathlib import Path
from typing import Any

from gateway_world import ORIGIN, World
from langgraph.checkpoint.memory import InMemorySaver
from thalam_agent.fakes import FakeModel, open_screen, release_keys_from
from thalam_agent.flow import Deps, build
from thalam_agent.jira import FileJira
from thalam_agent.lookups import Facts
from thalam_collector.company import read_company, to_graph
from thalam_gateway.app import AskBody, events
from thalam_gateway.turn import make_run_turn

ROOT = Path(__file__).resolve().parents[3]
COMPANY = read_company(ROOT / "evals" / "company")
PICK = json.dumps({"lookup": "upstream", "component": "cart-api", "version": ""})
SUMMARY = json.dumps({"summary": "cart-api depends on catalog-svc and pricing-svc."})
FACTS = Facts("what cart-api needs", ("catalog-svc 4.1", "pricing-svc 2.0"))
BODY = AskBody(question="what does cart-api depend on?")


def kinds(text: str) -> list[str]:
    return [line.removeprefix("event: ") for line in text.splitlines() if line.startswith("event:")]


def full(world: World) -> str:
    client, csrf = world.sign_in()
    return client.post("/api/ask", json={"question": "hi"},
                       headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}).text


def test_the_events_arrive_in_the_fixed_order(world: World) -> None:
    def script(user: str, question: str, thread: str, emit: Any) -> None:
        emit("screen", {"blocked": False, "notice": "", "layers": []})
        emit("facts", FACTS)
        emit("summary", "cart-api needs two services.")

    world.script = script
    assert kinds(full(world)) == ["screen", "facts", "summary", "done"]


def test_a_blocked_turn_gives_screen_then_done_and_no_facts(world: World) -> None:
    world.script = lambda u, q, t, emit: emit(
        "screen", {"blocked": True, "notice": "", "reply": "I only answer release questions.",
                   "layers": []})
    text = full(world)
    assert kinds(text) == ["screen", "done"] and '"blocked": true' in text
    assert "I only answer release questions." in text and "\u001b" not in text


def test_the_facts_leave_before_the_model_has_phrased_anything() -> None:
    release = threading.Event()

    def script(user: str, question: str, thread: str, emit: Any) -> None:
        emit("screen", {"blocked": False, "notice": "", "layers": []})
        emit("facts", FACTS)
        assert release.wait(timeout=10)  # the "model" is still thinking
        emit("summary", "done thinking")

    stream = events(script, "u", BODY, lambda text: None)
    assert next(stream).startswith("event: screen")
    assert next(stream).startswith("event: facts")  # arrives while the phrase step waits
    release.set()
    assert [chunk.split("\n")[0] for chunk in stream] == ["event: summary", "event: done"]


def test_an_exception_gives_one_plain_error_and_no_exception_text(world: World) -> None:
    def script(user: str, question: str, thread: str, emit: Any) -> None:
        raise RuntimeError("password=hunter2 at db-host.internal")

    world.script = script
    text = full(world)
    assert kinds(text) == ["error", "done"]
    assert "Something went wrong" in text and "hunter2" not in text and "RuntimeError" not in text


def test_control_characters_are_stripped_and_markup_stays_as_text(world: World) -> None:
    world.script = lambda u, q, t, emit: emit("summary", "ok <script>alert(1)</script>\x1b[31m")
    text = full(world)
    assert "\\u001b" not in text and "\x1b" not in text
    assert "<script>alert(1)</script>" in text  # escaping HTML is the page's job (Task 10)


def test_the_real_ask_emits_the_screen_first_then_facts_then_the_summary() -> None:
    model = FakeModel([PICK, SUMMARY])
    deps = Deps(model, lambda: to_graph(COMPANY), release_keys_from(COMPANY),
                FileJira(ROOT / "evals" / "company" / "jira" / "search.json"), date(2026, 12, 11))
    run = make_run_turn(build(deps, InMemorySaver()), open_screen(), lambda row: None, "fake",
                        threading.Lock())
    text = "".join(events(run, "oid-1", BODY, lambda t: None))
    assert kinds(text) == ["screen", "facts", "summary", "done"]
    assert "catalog-svc" in text
