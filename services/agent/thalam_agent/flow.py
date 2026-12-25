"""pick -> run -> phrase (SPEC-003-R1). State holds plain dicts so a checkpoint reads back."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from thalam_shared.graph import Graph
from thalam_shared.outcomes import OUTCOME_WORDS, notice
from thalam_shared.proposals import KIND, KIND_GO, KIND_PUBLISH

from thalam_agent import tracing
from thalam_agent.dora import DoraSource
from thalam_agent.jira import JiraSource
from thalam_agent.knowledge import KnowledgeSource
from thalam_agent.lookups import Facts, KeysOf, run
from thalam_agent.menu import Pick
from thalam_agent.model import Model
from thalam_agent.notes import NotesSource
from thalam_agent.phrase import phrase
from thalam_agent.pick import Turn, pick
from thalam_agent.proposals import ProposalSink
from thalam_agent.readiness import ReadinessSource
from thalam_agent.servicenow import ChangeSource
from thalam_agent.watches import WatchSource

HISTORY = 5


class ChatState(TypedDict, total=False):
    question: str
    user: str  # who asked and in which thread: only used to say who filed a proposal
    thread: str
    history: list[Turn]
    pick: dict[str, str]
    facts: dict[str, Any]
    summary: str
    verdict: str
    notice: str  # set when a paused thread resumes: what happened to the proposal


@dataclass(frozen=True)
class Deps:
    model: Model
    read_graph: Callable[[], Graph]
    release_keys: KeysOf
    jira: JiraSource
    today: date
    pick_model: Model | None = None  # the pick may use another model than the phrase step
    snow: ChangeSource | None = None  # None: ServiceNow is not configured (SPEC-006)
    kb: KnowledgeSource | None = None  # None: Foundry IQ is not configured (SPEC-006)
    proposals: ProposalSink | None = None  # None: proposing is not configured (SPEC-007)
    readiness: ReadinessSource | None = None  # None: the readiness lookups are off (SPEC-009)
    notes: NotesSource | None = None  # None: the release-notes lookup is off (SPEC-010)
    watches: WatchSource | None = None  # None: the watch lookup is off (SPEC-011)
    dora: DoraSource | None = None  # None: the DORA lookup is off (SPEC-022)


def facts_from(data: dict[str, Any]) -> Facts:
    return Facts(data["title"], tuple(data["lines"]),
                 tuple((label, text) for label, text in data["notes"]), data["outcome"],
                 data.get("quoted", 0), data.get("proposal", 0))


def build(deps: Deps, saver: BaseCheckpointSaver[Any]) -> CompiledStateGraph[Any, Any, Any, Any]:
    def pick_step(state: ChatState) -> ChatState:
        with tracing.span("pick"):
            found = pick(deps.pick_model or deps.model, state["question"],
                         state.get("history", []), sorted(deps.read_graph().components))
        # A new question starts clean: the last proposal's notice is not this turn's (SPEC-008-R9).
        return {"pick": found.model_dump(mode="json"), "notice": ""}

    def run_step(state: ChatState) -> ChatState:
        wanted = state["pick"]
        with tracing.span("run") as current:
            facts = run(Pick.model_validate(state["pick"]), deps.read_graph(), state["question"],
                        deps.today, deps.release_keys, deps.jira, deps.snow, deps.kb,
                        deps.proposals, (state.get("user", ""), state.get("thread", "")),
                        readiness=deps.readiness, notes=deps.notes,
                        watches=deps.watches, dora=deps.dora)
            current.set_attribute("thalam.lookup", wanted["lookup"])
            current.set_attribute("thalam.lines", len(facts.lines))
        # The history is kept here, not after wording: a model that goes down while wording
        # must not make the thread forget a turn whose facts were already shown.
        turn = Turn(question=state["question"], lookup=wanted["lookup"],
                    component=wanted["component"], version=wanted["version"])
        return {"facts": asdict(facts), "history": [*state.get("history", []), turn][-HISTORY:]}

    def phrase_step(state: ChatState) -> ChatState:
        facts = facts_from(state["facts"])
        summary, verdict = "", "not summarised"
        if facts.outcome == "answered":
            with tracing.span("phrase"):
                summary, verdict = phrase(deps.model, state["question"], facts,
                                          sorted(deps.read_graph().components))
        return {"summary": summary, "verdict": verdict}

    def wait_step(state: ChatState) -> ChatState:
        """Pause until the executor records what happened to the proposal this turn filed.

        Nothing else lives in this node: on resume LangGraph runs it again from the top, so
        anything above `interrupt` would run twice. The only thing that may resume it is one of the
        six outcome words; anything else raises and the thread stays paused."""
        number = int(state["facts"]["proposal"])
        result = interrupt({"proposal": number})
        if not isinstance(result, str) or result not in OUTCOME_WORDS:
            raise ValueError("unknown outcome")
        wanted = state["pick"]
        kind = {"propose_go_no_go": KIND_GO,
                "propose_publish_notes": KIND_PUBLISH}.get(wanted["lookup"], KIND)
        return {"notice": notice(result, wanted["component"], wanted["version"], number, kind)}

    def after_word(state: ChatState) -> str:
        return "wait" if int(state["facts"].get("proposal", 0)) > 0 else END

    # The node names differ from the state keys: LangGraph refuses a node called "pick".
    builder = StateGraph(ChatState)
    builder.add_node("choose", pick_step)
    builder.add_node("look", run_step)
    builder.add_node("word", phrase_step)
    builder.add_edge(START, "choose")
    builder.add_edge("choose", "look")
    builder.add_edge("look", "word")
    builder.add_node("wait", wait_step)
    builder.add_conditional_edges("word", after_word, {"wait": "wait", END: END})
    builder.add_edge("wait", END)
    return builder.compile(checkpointer=saver)
