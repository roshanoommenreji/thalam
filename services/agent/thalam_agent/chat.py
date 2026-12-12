"""One turn: run the graph, record each step, then show it (SPEC-003-R1, R9, R11).

The facts are shown the moment the lookup finishes, before the model is asked to word them, so a
slow model never holds back what code already knows. Each thing shown is recorded first: a row
that cannot be written stops what it guards.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph.state import CompiledStateGraph

from thalam_agent import tracing
from thalam_agent.errors import AuditFailed as AuditFailed  # re-exported: callers import it here
from thalam_agent.flow import facts_from
from thalam_agent.lookups import Facts, render
from thalam_agent.model import ModelUnavailable
from thalam_agent.store import AuditRow
from thalam_agent.untrusted import flatten

_THREAD = re.compile(r"[A-Za-z0-9_.-]{1,40}")
_FACTS_SHOWN = "-"  # the first row's verdict: no summary has been judged yet
_DOWN = "dropped: model unavailable"


@dataclass(frozen=True)
class Reply:
    facts: Facts
    summary: str
    verdict: str

    def text(self) -> str:
        """Everything a person would have been shown for this turn."""
        shown = render(self.facts)
        return f"{shown}\nModel summary: {self.summary}" if self.summary else shown


def thread_id(user: str, thread: str) -> str:
    if not _THREAD.fullmatch(thread) or thread.startswith("."):
        raise ValueError("a thread name is 1 to 40 letters, digits, '_', '.' or '-'")
    if ":" in user:  # the key is "user:thread"; a colon in the user could pose as another's thread
        raise ValueError("a user name with ':' cannot own a thread")
    return f"{user}:{thread}"


def ask(app: CompiledStateGraph[Any, Any, Any, Any], question: str, *, user: str, thread: str,
        model_name: str, audit: Callable[[AuditRow], None],
        show: Callable[[str], None]) -> Reply:
    question = flatten(question)
    config: RunnableConfig = {"configurable": {"thread_id": thread_id(user, thread)}}
    wanted: dict[str, str] = {"lookup": "none", "component": "", "version": ""}
    facts: Facts | None = None

    def record(lookup: str, component: str, version: str, outcome: str, verdict: str) -> None:
        try:
            audit(AuditRow(user, thread, question, lookup, component, version, outcome, verdict,
                           model_name))
        except Exception as exc:  # fail closed whatever the cause
            raise AuditFailed(type(exc).__name__) from exc

    def record_pick(outcome: str, verdict: str) -> None:
        record(wanted["lookup"], wanted["component"], wanted["version"], outcome, verdict)

    summary, verdict = "", "not summarised"
    # One trace per turn. The attributes are names and numbers the code chose: never the question.
    with tracing.span("chat turn", **{"langfuse.trace.name": "chat turn",
                                      "langfuse.session.id": thread}) as root:
        try:
            for update in app.stream({"question": question}, config, stream_mode="updates"):
                if "choose" in update:
                    wanted = update["choose"]["pick"]
                if "look" in update:
                    facts = facts_from(update["look"]["facts"])
                    record_pick(facts.outcome, _FACTS_SHOWN)
                    show(render(facts))
                if "word" in update:
                    summary, verdict = update["word"]["summary"], update["word"]["verdict"]
        except ModelUnavailable:
            if facts is None:
                record("none", "", "", "unavailable", "model unavailable")
                root.set_attribute("thalam.outcome", "unavailable")
                raise
            summary, verdict = "", _DOWN  # the facts are already on screen
        assert facts is not None
        if facts.outcome == "answered":  # a summary was asked for, so its verdict is recorded
            record_pick(facts.outcome, verdict)
            if summary:
                show(f"Model summary: {summary}")
            elif verdict.startswith("dropped"):
                show(f"(model summary {verdict})")
        root.set_attribute("thalam.outcome", facts.outcome)
        root.set_attribute("thalam.verdict", verdict.split(":")[0])
    return Reply(facts, summary, verdict)
