"""One turn: run the graph, record each step, then show it (SPEC-003-R1, R9, R11).

The facts are shown the moment the lookup finishes, before the model is asked to word them, so a
slow model never holds back what code already knows. Each thing shown is recorded first: a row
that cannot be written stops what it guards.
"""

from __future__ import annotations

import re
import time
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
from thalam_agent.screen import NOT_RECORDED, Checker
from thalam_agent.store import AuditRow
from thalam_agent.untrusted import flatten

_THREAD = re.compile(r"[A-Za-z0-9_.-]{1,40}")
_FACTS_SHOWN = "-"  # the first row's verdict: no summary has been judged yet
_DOWN = "dropped: model unavailable"
MS_PER_SECOND = 10**3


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


def _paused_for(app: CompiledStateGraph[Any, Any, Any, Any], config: RunnableConfig) -> int:
    """The proposal number this thread is paused on, or 0 when it is free to take a question."""
    state = app.get_state(config)
    if "wait" not in state.next:
        return 0
    return int(state.values.get("facts", {}).get("proposal", 0))


def _nobody(kind: str, payload: Any) -> None:
    """The default observer: the command line shows text, and needs nothing structured."""


def ask(app: CompiledStateGraph[Any, Any, Any, Any], question: str, *, user: str, thread: str,
        model_name: str, audit: Callable[[AuditRow], None],
        show: Callable[[str], None], screen: Checker,
        observe: Callable[[str, Any], None] = _nobody,
        clock: Callable[[], float] = time.monotonic) -> Reply:
    began = clock()
    config: RunnableConfig = {"configurable": {"thread_id": thread_id(user, thread)}}
    # The screen runs here, before the graph: LangGraph checkpoints a turn's input before any
    # node runs, so a screen inside the graph would store the raw question (SPEC-005-R6, R10).
    checked = screen.check(flatten(question))
    question = checked.text or NOT_RECORDED  # raw text goes no further than this line
    wanted: dict[str, str] = {"lookup": "none", "component": "", "version": ""}
    facts: Facts | None = None

    def record(lookup: str, component: str, version: str, outcome: str, verdict: str) -> None:
        try:
            audit(AuditRow(user, thread, question, lookup, component, version, outcome, verdict,
                           model_name, checked.line(),
                           round((clock() - began) * MS_PER_SECOND)))
        except Exception as exc:  # fail closed whatever the cause
            raise AuditFailed(type(exc).__name__) from exc

    def record_pick(outcome: str, verdict: str) -> None:
        record(wanted["lookup"], wanted["component"], wanted["version"], outcome, verdict)

    summary, verdict = "", "not summarised"
    # One trace per turn. The attributes are names and numbers the code chose: never the question.
    with tracing.span("chat turn", **{"langfuse.trace.name": "chat turn",
                                      "langfuse.session.id": thread,
                                      "langfuse.user.id": user,
                                      "thalam.screen": checked.line()}) as root:
        observe("screen", {"blocked": checked.blocked, "notice": checked.notice,
                           "reply": checked.reply,
                           "layers": [{"layer": v.layer, "blocked": v.blocked,
                                       "score": round(v.score, 3), "ms": v.ms}
                                      for v in checked.verdicts]})
        if checked.blocked:
            verdict = f"blocked: {checked.blocked_by()}"
            record("none", "", "", "refused", verdict)
            show(checked.reply)
            root.set_attribute("thalam.outcome", "refused")
            root.set_attribute("thalam.verdict", "blocked")
            return Reply(Facts(checked.reply, (), outcome="refused"), "", verdict)
        if checked.notice:
            show(checked.notice)
        waiting = _paused_for(app, config)
        if waiting:
            # A new question on a paused thread would end the pause, and the outcome would never
            # reach this chat. The thread answers nothing until a person has decided (SPEC-008-R9).
            title = f"This thread is waiting for proposal {waiting} to be decided"
            lines = ("it can answer again once the outcome is recorded",
                     "to ask something else now, open another thread")
            paused = Facts(title, lines, outcome="refused")
            record("none", "", "", "refused", "paused: waiting for a decision")
            show(render(paused))
            observe("facts", paused)
            root.set_attribute("thalam.outcome", "refused")
            root.set_attribute("thalam.verdict", "paused")
            return Reply(paused, "", "paused: waiting for a decision")
        try:
            for update in app.stream({"question": question, "user": user, "thread": thread}, config,
                                stream_mode="updates"):
                if "choose" in update:
                    wanted = update["choose"]["pick"]
                if "look" in update:
                    facts = facts_from(update["look"]["facts"])
                    record_pick(facts.outcome, _FACTS_SHOWN)
                    show(render(facts))
                    observe("facts", facts)
                if "word" in update:
                    summary, verdict = update["word"]["summary"], update["word"]["verdict"]
                if "__interrupt__" in update and facts is not None and facts.proposal:
                    # Not an error: the thread waits for a person. The page learns it from this.
                    observe("waiting", {"proposal": facts.proposal, "thread": thread})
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
                observe("summary", summary)
            elif verdict.startswith("dropped"):
                show(f"(model summary {verdict})")
                observe("note", f"(model summary {verdict})")
        root.set_attribute("thalam.outcome", facts.outcome)
        root.set_attribute("thalam.verdict", verdict.split(":")[0])
    return Reply(facts, summary, verdict)
