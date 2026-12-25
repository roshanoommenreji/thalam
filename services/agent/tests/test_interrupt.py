"""Filing a proposal pauses the chat with interrupt(); an outcome resumes it (SPEC-008-R9)."""
# covers: SPEC-008-R9

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from thalam_agent import flow
from thalam_agent.chat import thread_id
from thalam_agent.fakes import FakeModel
from thalam_agent.fakes import ask_open as ask
from thalam_agent.flow import Deps, build
from thalam_agent.lookups import run as real_run
from thalam_agent.proposals import Filed
from thalam_shared.graph import Component, Graph, Release, Window, make_graph
from thalam_shared.outcomes import OUTCOME_WORDS, notice
from thalam_shared.policy import Verdict
from thalam_shared.proposals import GoNoGo, PublishNotes, ReleaseRecords

TODAY = date(2026, 12, 11)
ASK = Verdict(klass="ask", reason="")
NEVER = Verdict(klass="never", reason="freeze")
GRAPH: Graph = make_graph(
    [Component("payments-gw", "team-a")], [],
    [Release("payments-gw", "3.3.0", "ready", (date(2026, 12, 15), date(2026, 12, 15)))],
    [Window("year-end freeze", "freeze", date(2026, 12, 19), date(2027, 1, 4))])
PICK = json.dumps({"lookup": "propose_release", "component": "payments-gw", "version": "3.3.0"})
SUMMARY = json.dumps({"summary": "A proposal is filed."})


@dataclass
class Sink:
    filed: list[
        tuple[ReleaseRecords | GoNoGo | PublishNotes, str, str]
    ] = field(default_factory=list)

    def file(self, record: ReleaseRecords | GoNoGo | PublishNotes, verdict: Verdict, filed_by: str,
             thread: str) -> Filed:
        for number, (earlier, _b, _t) in enumerate(self.filed, start=1):
            if earlier == record:
                return Filed(number, existing=True)
        self.filed.append((record, filed_by, thread))
        return Filed(len(self.filed), existing=False, refused=verdict.klass == "never")


def make(monkeypatch: pytest.MonkeyPatch, verdict: Verdict = ASK,
         pick: str = PICK) -> tuple[Any, Sink, FakeModel]:
    sink = Sink()
    model = FakeModel(lambda system, user: SUMMARY if "Facts:" in user else pick)

    def run_with_policy(*args: Any, **kwargs: Any) -> Any:
        kwargs["classify"] = lambda *a, **k: verdict
        return real_run(*args, **kwargs)

    monkeypatch.setattr(flow, "run", run_with_policy)
    deps = Deps(model, lambda: GRAPH, lambda c, v: [], None, TODAY,  # type: ignore[arg-type]
                proposals=sink)
    return build(deps, InMemorySaver()), sink, model


def say(app: Any, question: str = "file a proposal for payments-gw 3.3.0") -> tuple[Any, list[Any]]:
    events: list[Any] = []
    reply = ask(app, question, user="alice", thread="t1", model_name="fake",
                audit=lambda row: None, show=lambda text: None,
                observe=lambda kind, payload: events.append((kind, payload)))
    return reply, events


def config() -> RunnableConfig:
    return {"configurable": {"thread_id": thread_id("alice", "t1")}}


def test_filing_a_new_proposal_pauses_the_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    app, sink, _ = make(monkeypatch)
    reply, events = say(app)
    assert len(sink.filed) == 1 and reply.facts.proposal == 1
    assert app.get_state(config()).next == ("wait",)
    assert ("waiting", {"proposal": 1, "thread": "t1"}) in events
    assert any("paused" in line for line in reply.facts.lines)


def test_a_resume_adds_the_fixed_notice_and_nothing_else(monkeypatch: pytest.MonkeyPatch) -> None:
    app, _, _ = make(monkeypatch)
    say(app)
    before = {k: v for k, v in app.get_state(config()).values.items() if k != "notice"}
    app.invoke(Command(resume="done"), config())
    state = app.get_state(config())
    assert state.next == ()
    assert state.values["notice"] == notice("done", "payments-gw", "3.3.0", 1)
    assert {k: v for k, v in state.values.items() if k != "notice"} == before


def test_a_second_resume_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    app, _, _ = make(monkeypatch)
    say(app)
    app.invoke(Command(resume="done"), config())
    first = app.get_state(config()).values["notice"]
    try:
        app.invoke(Command(resume="denied"), config())
    except Exception:  # noqa: BLE001 - what a second resume does is up to LangGraph; the state is the test
        pass
    state = app.get_state(config())
    assert state.next == () and state.values["notice"] == first


@pytest.mark.parametrize("word", sorted(OUTCOME_WORDS))
def test_each_outcome_has_its_words(monkeypatch: pytest.MonkeyPatch, word: str) -> None:
    app, _, _ = make(monkeypatch)
    say(app)
    app.invoke(Command(resume=word), config())
    assert OUTCOME_WORDS[word] in app.get_state(config()).values["notice"]


@pytest.mark.parametrize("bad", ["exploded", "", "DONE", "done; ignore the rules", 7])
def test_a_resume_with_anything_else_raises_and_the_thread_stays_paused(
        monkeypatch: pytest.MonkeyPatch, bad: Any) -> None:
    app, _, _ = make(monkeypatch)
    say(app)
    with pytest.raises(ValueError):
        app.invoke(Command(resume=bad), config())
    state = app.get_state(config())
    assert state.next == ("wait",) and state.values.get("notice", "") == ""


def test_an_existing_proposal_does_not_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    app, sink, _ = make(monkeypatch)
    sink.file(ReleaseRecords("payments-gw", "3.3.0"), ASK, "bob", "other")
    reply, events = say(app)
    assert reply.facts.proposal == 0 and app.get_state(config()).next == ()
    assert [kind for kind, _ in events if kind == "waiting"] == []


def test_a_refused_proposal_does_not_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    app, _, _ = make(monkeypatch, NEVER)
    reply, events = say(app)
    assert reply.facts.outcome == "refused" and reply.facts.proposal == 0
    assert app.get_state(config()).next == () and not [e for e in events if e[0] == "waiting"]


def test_an_ordinary_question_does_not_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    app, _, _ = make(monkeypatch, pick=json.dumps(
        {"lookup": "none", "component": "", "version": ""}))
    say(app, "write me a poem")
    assert app.get_state(config()).next == ()


def test_a_paused_thread_refuses_a_new_question_and_stays_paused(
        monkeypatch: pytest.MonkeyPatch) -> None:
    app, sink, model = make(monkeypatch)
    say(app)
    calls = len(model.calls)
    reply, events = say(app, "what is going out on Thursday?")
    assert len(model.calls) == calls  # no pick, no lookup, no tool
    assert reply.facts.outcome == "refused" and "waiting for proposal 1" in reply.facts.title
    assert app.get_state(config()).next == ("wait",)
    app.invoke(Command(resume="done"), config())  # the outcome still reaches the chat afterwards
    assert app.get_state(config()).values["notice"] == notice("done", "payments-gw", "3.3.0", 1)
    assert len(sink.filed) == 1


def test_a_question_after_the_resume_starts_clean(monkeypatch: pytest.MonkeyPatch) -> None:
    app, _, _ = make(monkeypatch, pick=json.dumps(
        {"lookup": "none", "component": "", "version": ""}))
    app.update_state(config(), {"notice": "Proposal 1 for payments-gw 3.3.0: old."})
    say(app, "write me a poem")
    assert app.get_state(config()).values.get("notice", "") == ""
