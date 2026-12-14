"""pick -> run -> phrase (SPEC-003-R1). State holds plain dicts so a checkpoint reads back."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from thalam_shared.graph import Graph

from thalam_agent import tracing
from thalam_agent.jira import JiraSource
from thalam_agent.knowledge import KnowledgeSource
from thalam_agent.lookups import Facts, KeysOf, run
from thalam_agent.menu import Pick
from thalam_agent.model import Model
from thalam_agent.phrase import phrase
from thalam_agent.pick import Turn, pick
from thalam_agent.proposals import ProposalSink
from thalam_agent.servicenow import ChangeSource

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


def facts_from(data: dict[str, Any]) -> Facts:
    return Facts(data["title"], tuple(data["lines"]),
                 tuple((label, text) for label, text in data["notes"]), data["outcome"],
                 data.get("quoted", 0))


def build(deps: Deps, saver: BaseCheckpointSaver[Any]) -> CompiledStateGraph[Any, Any, Any, Any]:
    def pick_step(state: ChatState) -> ChatState:
        with tracing.span("pick"):
            found = pick(deps.pick_model or deps.model, state["question"],
                         state.get("history", []), sorted(deps.read_graph().components))
        return {"pick": found.model_dump(mode="json")}

    def run_step(state: ChatState) -> ChatState:
        wanted = state["pick"]
        with tracing.span("run") as current:
            facts = run(Pick.model_validate(state["pick"]), deps.read_graph(), state["question"],
                        deps.today, deps.release_keys, deps.jira, deps.snow, deps.kb,
                        deps.proposals, (state.get("user", ""), state.get("thread", "")))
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

    # The node names differ from the state keys: LangGraph refuses a node called "pick".
    builder = StateGraph(ChatState)
    builder.add_node("choose", pick_step)
    builder.add_node("look", run_step)
    builder.add_node("word", phrase_step)
    builder.add_edge(START, "choose")
    builder.add_edge("choose", "look")
    builder.add_edge("look", "word")
    builder.add_edge("word", END)
    return builder.compile(checkpointer=saver)
