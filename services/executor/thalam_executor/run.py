"""One pass of the executor (SPEC-007-R5, R7 to R10).

For every proposal that needs attention: judge it (gate.py), and if it is approved and fresh, take
its steps in order. Before each step the policy is asked again with the graph as it is now, so a
release that entered a freeze after the approval is refused at the door. In dry-run nothing is
sent anywhere: a `would_do` row says what a live run would do. Every step is recorded the moment
it finishes, and each step looks before it creates, so a rerun after a crash changes nothing that
already exists.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy import Connection
from thalam_shared import policy
from thalam_shared.graph import Graph, UnknownName, in_freeze, release
from thalam_shared.policy import CheckInput, WatchInput
from thalam_shared.policy import Verdict as PolicyVerdict
from thalam_shared.proposals import (
    KIND_CLOSE,
    KIND_CLOSE_ISSUES,
    KIND_GO,
    KIND_NO_GO,
    STEP_GO,
    STEP_ROLLBACK,
    STEPS,
    CloseRelease,
    ReleaseRecords,
)

from thalam_executor import gate, store
from thalam_executor.steps import StepFailed

Begin = Callable[[], AbstractContextManager[Connection]]
ReadGraph = Callable[[], AbstractContextManager[Graph]]
Classify = Callable[..., PolicyVerdict]
DRY_RUN, LIVE = "dry-run", "live"
MODES = (DRY_RUN, LIVE)


def run_once(begin: Begin, read_graph: ReadGraph, writers: Mapping[str, Any] | None,
             mode: str, minutes: int, classify: Classify = policy.classify,
             max_age: int = 60) -> list[str]:
    """Process every proposal that needs it. Returns plain report lines."""
    if mode not in MODES:
        raise ValueError(f"EXECUTOR_MODE must be {DRY_RUN} or {LIVE}")
    if mode == LIVE and writers is None:
        raise ValueError("live mode needs the writers")
    report: list[str] = []
    with begin() as connection:
        found = store.candidates(connection, minutes, max_age)
    for candidate in found:
        verdict = gate.judge(candidate)
        label = f"proposal {candidate.number} ({candidate.component} {candidate.version})"
        if verdict.kind == "wait":
            continue
        if verdict.kind == "close":
            with begin() as connection:
                store.record_outcome(connection, candidate.number, verdict.outcome)
            report.append(f"{label}: {verdict.outcome}")
            continue
        report.append(f"{label}: {_act(begin, read_graph, writers, mode, candidate, classify)}")
    return report


def _act(begin: Begin, read_graph: ReadGraph, writers: Mapping[str, Any] | None, mode: str,
         c: store.Candidate, classify: Classify) -> str:
    record = ReleaseRecords(c.component, c.version)  # validated again, from the database
    with read_graph() as graph:
        try:
            found = release(graph, c.component, c.version)
            state, frozen = found.state, in_freeze(graph, found)
        except UnknownName:
            state, frozen = "unknown", False  # the policy turns this into never/unknown
    if c.kind in (KIND_GO, KIND_NO_GO):
        return _record_go(begin, mode, c, state, frozen, classify)
    if c.kind in (KIND_CLOSE, KIND_CLOSE_ISSUES):
        return _close(begin, writers, mode, c, state, frozen, classify)
    taken: list[str] = []
    finished = [s for s in STEPS if c.done(s)]  # real work only: a would_do is not work
    for step in STEPS:
        if c.done(step):
            continue
        # The policy again, against the graph as it is now (R5), before every single step.
        said = classify(step, state, frozen)
        if said.klass != "ask":
            with begin() as connection:
                store.record_outcome(connection, c.number, "partial" if finished else "refused")
            return f"refused by policy before {step}: {said.reason}"
        if mode == DRY_RUN:
            if not c.has(step, "would_do"):
                with begin() as connection:
                    store.record_execution(connection, c.number, step, "would_do", "dry-run")
                taken.append(f"would do {step}")
            continue
        assert writers is not None  # run_once checked
        try:
            result, detail = writers[step].ensure(record)
        except StepFailed as exc:
            with begin() as connection:
                store.record_execution(connection, c.number, step, "failed", exc.detail)
            return f"{step} failed ({exc.detail}); it will be tried again"
        with begin() as connection:
            store.record_execution(connection, c.number, step, result, detail)
        finished.append(step)
        taken.append(f"{step} {result}")
    if mode == LIVE:
        with begin() as connection:
            store.record_outcome(connection, c.number, "done")
        taken.append("done")
    return "; ".join(taken) or "nothing to do"


def _record_go(begin: Begin, mode: str, c: store.Candidate, state: str, frozen: bool,
               classify: Classify) -> str:
    """A go or no-go has one step, and it writes nothing outside Postgres: the approved decision
    is the record (SPEC-009-R12). The policy is asked again first, against the graph as it is now
    and the readiness run the proposal cites, so a freeze that began after the approval refuses a
    go but never a no-go. No writer is looked up, so there is nothing here that could call out."""
    call = "go" if c.kind == KIND_GO else "no-go"
    said = classify(STEP_GO, state, frozen, check=CheckInput(call, c.check_verdict, c.fresh))
    if said.klass != "ask":
        with begin() as connection:
            store.record_outcome(connection, c.number, "refused")
        return f"refused by policy before {STEP_GO}: {said.reason}"
    if mode == DRY_RUN:
        if c.has(STEP_GO, "would_do"):
            return "nothing to do"
        with begin() as connection:
            store.record_execution(connection, c.number, STEP_GO, "would_do", "dry-run")
        return f"would do {STEP_GO}"
    taken: list[str] = []
    if not c.done(STEP_GO):
        with begin() as connection:
            store.record_execution(connection, c.number, STEP_GO, "done", "go recorded")
        taken.append(f"{STEP_GO} done")
    with begin() as connection:
        store.record_outcome(connection, c.number, "done")
    taken.append("done")
    return "; ".join(taken)


def _close(begin: Begin, writers: Mapping[str, Any] | None, mode: str, c: store.Candidate,
           state: str, frozen: bool, classify: Classify) -> str:
    """Close a release's records (SPEC-011-R10, R11). The call is the proposal's kind, checked by
    the policy against the watch run it cites, before every step. The rollback recommendation is
    a record and calls nothing: a person rolls back."""
    call = "healthy" if c.kind == KIND_CLOSE else "degraded"
    record = CloseRelease(c.component, c.version, call, c.watch_run_id)
    taken: list[str] = []
    finished = [s for s in record.steps if c.done(s)]
    for step in record.steps:
        if c.done(step):
            continue
        said = classify(step, state, frozen, outcome=record.outcome,
                        post_release_check=c.watch_verdict == "healthy" and c.watch_fresh,
                        watch=WatchInput(c.watch_verdict, c.watch_fresh))
        if said.klass != "ask":
            with begin() as connection:
                store.record_outcome(connection, c.number, "partial" if finished else "refused")
            return f"refused by policy before {step}: {said.reason}"
        if mode == DRY_RUN:
            if not c.has(step, "would_do"):
                with begin() as connection:
                    store.record_execution(connection, c.number, step, "would_do", "dry-run")
                taken.append(f"would do {step}")
            continue
        if step == STEP_ROLLBACK:
            result, detail = "done", "rollback recommended"
        else:
            assert writers is not None  # run_once checked
            try:
                result, detail = writers[step].ensure(record)
            except StepFailed as exc:
                with begin() as connection:
                    store.record_execution(connection, c.number, step, "failed", exc.detail)
                return f"{step} failed ({exc.detail}); it will be tried again"
        with begin() as connection:
            store.record_execution(connection, c.number, step, result, detail)
        finished.append(step)
        taken.append(f"{step} {result}")
    if mode == LIVE:
        with begin() as connection:
            if call == "healthy":
                store.record_released(connection, c.component, c.version)
            store.record_outcome(connection, c.number, "done")
        taken.append("done")
    return "; ".join(taken) or "nothing to do"
