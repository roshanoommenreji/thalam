"""The executor acts only on an approved, unexpired, unfinished `ask` proposal (SPEC-007-R7).

`judge` is pure, so the table is exhaustive; the expiry test then shows the database, not the
executor's clock, decides what is expired."""
# covers: SPEC-007-R7

from __future__ import annotations

import pytest
from executor_world import Shop
from sqlalchemy.orm import Session
from thalam_executor import gate, store
from thalam_executor.store import Candidate
from thalam_shared.proposals import STEP_JIRA, STEP_SNOW


def cand(status: str = "pending", verdict: str = "", expired: bool = False,
         steps: tuple[tuple[str, str], ...] = (), since: int | None = None) -> Candidate:
    return Candidate(1, "payments-gw", "3.3.0", status, verdict, expired, steps, since)


@pytest.mark.parametrize("candidate, kind, outcome", [
    (cand("refused"), "close", "refused"),
    (cand("refused", "approve"), "close", "refused"),   # never approvable, whatever was typed
    (cand(verdict="deny"), "close", "denied"),
    (cand(verdict="deny", expired=True), "close", "denied"),
    (cand(expired=True), "close", "expired"),           # nobody decided in time
    (cand(verdict="approve", expired=True), "close", "expired"),
    (cand(verdict="approve", expired=True, steps=((STEP_JIRA, "done"),)), "close", "partial"),
    (cand(verdict="approve", expired=True, steps=((STEP_JIRA, "failed"),)), "close", "failed"),
    (cand(verdict="approve", expired=True, steps=((STEP_JIRA, "would_do"),)), "close", "expired"),
    (cand(), "wait", ""),                               # undecided, still inside its window
    (cand(verdict="approve"), "act", ""),
    (cand(verdict="approve", steps=((STEP_JIRA, "done"),)), "act", ""),
    (cand(verdict="approve", steps=((STEP_JIRA, "failed"),), since=5), "wait", ""),
    (cand(verdict="approve", steps=((STEP_JIRA, "failed"),), since=gate.RETRY_SECONDS), "act", ""),
])
def test_what_the_gate_decides(candidate: Candidate, kind: str, outcome: str) -> None:
    verdict = gate.judge(candidate)
    assert (verdict.kind, verdict.outcome) == (kind, outcome)


def test_a_step_is_done_only_when_it_finished_or_already_existed() -> None:
    c = cand(steps=((STEP_JIRA, "done"), (STEP_SNOW, "would_do")))
    assert c.done(STEP_JIRA) and not c.done(STEP_SNOW)
    assert c.has(STEP_SNOW, "would_do")


def test_the_database_decides_who_is_expired(shop: Shop) -> None:
    fresh = shop.file("3.3.0", decision="approve", age="30 minutes")
    stale = shop.file("3.4.0", decision="approve", age="5 hours")
    waiting = shop.file("3.5.0", age="10 minutes")
    connection = shop.as_executor()
    by_number = {c.number: c for c in store.candidates(connection, 240)}
    assert by_number[fresh].expired is False and by_number[stale].expired is True
    assert waiting not in by_number  # undecided and inside its window: not even a candidate
    shorter = {c.number: c for c in store.candidates(connection, 10)}
    assert shorter[fresh].expired is True  # same rows, a shorter window read in SQL


def test_a_proposal_with_an_outcome_is_never_a_candidate_again(shop: Shop,
                                                               db: Session) -> None:
    number = shop.file(decision="approve")
    connection = shop.as_executor()
    store.record_outcome(connection, number, "done")
    assert store.candidates(connection, 240) == []
