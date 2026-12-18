"""One watch of one deployment (SPEC-011-R6, R7).

Wait out the window, read the signals for the same length of time before and after the
deployment, judge them in code, store the run, and file a proposal to close the records: healthy
or with issues. An unknown verdict files nothing. Nothing is written until the reads are done, so
stopping it part-way leaves no trace, and no database transaction is open while it waits.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import Connection
from thalam_agent.proposals import Filed
from thalam_shared import policy
from thalam_shared.graph import Graph, in_freeze, release
from thalam_shared.policy import Verdict, WatchInput
from thalam_shared.proposals import CloseRelease

from thalam_watcher import store
from thalam_watcher.verdict import Period, Signal, judge

NAP_SECONDS = 30


class CannotWatch(LookupError):
    """There is nothing to watch: no deployment on record, or the release has moved on."""


class Metrics(Protocol):
    def period(self, component: str, end: datetime, seconds: int) -> Period: ...


class CloseSink(Protocol):
    def file(self, record: CloseRelease, verdict: Verdict, filed_by: str,
             thread: str) -> Filed: ...


@dataclass(frozen=True)
class Watch:
    """Everything a watch reads from and writes to, each one replaceable in a test."""

    begin: Callable[[], AbstractContextManager[Connection]]
    read_graph: Callable[[], AbstractContextManager[Graph]]
    metrics: Metrics
    sink: CloseSink
    window_minutes: int
    expiry_minutes: int
    classify: Callable[..., Verdict] = policy.classify
    sleep: Callable[[float], None] = time.sleep
    say: Callable[[str], None] = print


@dataclass(frozen=True)
class Watched:
    run_id: int
    verdict: str
    signals: tuple[Signal, ...]
    proposal: int | None
    note: str  # one plain line on what happened next


def run_watch(watch: Watch, component: str, version: str, filed_by: str) -> Watched:
    with watch.begin() as connection:
        found = store.latest_deployment(connection, component, version)
    if found is None:
        raise CannotWatch(f"no deployment of {component} {version} is on record")
    deployment_id, deployed_at = found
    state, _ = _release(watch, component, version)
    if state != "verifying":
        raise CannotWatch(f"{component} {version} is {state}, not verifying")
    _wait(watch, deployment_id)
    seconds = watch.window_minutes * 60
    before = watch.metrics.period(component, deployed_at, seconds)
    after = watch.metrics.period(component, deployed_at + timedelta(seconds=seconds), seconds)
    verdict, signals = judge(before, after)
    with watch.begin() as connection:
        run_id = store.write_run(connection, deployment_id, verdict, watch.window_minutes,
                                 signals)
    if verdict == "unknown":
        return Watched(run_id, verdict, signals, None,
                       "nothing was filed: the signals could not be read well enough")
    with watch.begin() as connection:
        already = store.open_close(connection, component, version, watch.expiry_minutes)
    if already is not None:
        return Watched(run_id, verdict, signals, None,
                       f"proposal {already} to close it is still open, so no second one was filed")
    record = CloseRelease(component, version, verdict, run_id)
    said = _ask(watch, record)
    filed = watch.sink.file(record, said, filed_by, "watch")
    note = (f"proposal {filed.number} was refused by policy: {said.reason}" if filed.refused
            else f"proposal {filed.number} is waiting for a person to decide")
    return Watched(run_id, verdict, signals, filed.number, note)


def _release(watch: Watch, component: str, version: str) -> tuple[str, bool]:
    with watch.read_graph() as graph:
        found = release(graph, component, version)
        return found.state, in_freeze(graph, found)


def _wait(watch: Watch, deployment_id: int) -> None:
    while True:
        with watch.begin() as connection:
            left = store.seconds_left(connection, deployment_id, watch.window_minutes)
        if left <= 0:
            return
        watch.say(f"watching: {int(left)} s of the window left")
        watch.sleep(min(left, NAP_SECONDS))


def _ask(watch: Watch, record: CloseRelease) -> Verdict:
    """The policy's answer for every step of this close; the first refusal speaks for them all."""
    state, frozen = _release(watch, record.component, record.version)
    said = None
    for step in record.steps:
        said = watch.classify(step, state, frozen, outcome=record.outcome,
                              post_release_check=record.call == "healthy",
                              watch=WatchInput(record.call, True))
        if said.klass != "ask":
            break
    assert said is not None  # every close has steps
    return said
