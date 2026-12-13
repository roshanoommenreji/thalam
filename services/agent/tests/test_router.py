# covers: SPEC-004-R4, SPEC-004-R5, SPEC-004-R8
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from thalam_agent.calls import CallRow, Recorded
from thalam_agent.fakes import FakeModel, release_keys_from
from thalam_agent.fakes import ask_open as ask
from thalam_agent.flow import Deps, build
from thalam_agent.hosted import HostedUnavailable
from thalam_agent.jira import FileJira
from thalam_agent.model import ModelUnavailable
from thalam_agent.router import Cap, PickRouter
from thalam_collector.company import read_company, to_graph

ROOT = Path(__file__).resolve().parents[3]
COMPANY = read_company(ROOT / "evals" / "company")
PICK = json.dumps({"lookup": "none", "component": "", "version": ""})
RELEASES = json.dumps({"lookup": "upstream", "component": "cart-api", "version": ""})
SUMMARY = json.dumps({"summary": "cart-api depends on catalog-svc and pricing-svc."})


def no_cost(tokens_in: int, tokens_out: int) -> Decimal:
    return Decimal(0)


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def build_router(
    hosted_script: Any,
    *,
    spent: Decimal = Decimal(0),
    enabled: bool = True,
    clock: Clock | None = None,
    local_script: Any = None,
) -> tuple[PickRouter, list[CallRow], list[str], Recorded, Recorded]:
    rows: list[CallRow] = []
    notes: list[str] = []
    local = Recorded(
        FakeModel(local_script or [PICK] * 10),
        purpose="pick", provider="local", thread="t", write=rows.append, price=no_cost,
    )
    hosted = Recorded(
        FakeModel(hosted_script),
        purpose="pick", provider="hosted", thread="t", write=rows.append,
        price=lambda i, o: Decimal("0.00001"),
    )
    cap = Cap(Decimal(10), lambda: spent, price=no_cost)
    router = PickRouter(local, hosted if enabled else None, cap, notes.append,
                        clock=clock or Clock())
    return router, rows, notes, local, hosted


def calls_of(model: Recorded) -> list[tuple[str, str]]:
    fake = model.inner
    assert isinstance(fake, FakeModel)
    return fake.calls


def boom(reason: str) -> Callable[[str, str], str]:
    def raise_it(system: str, user: str) -> str:
        raise HostedUnavailable(reason)

    return raise_it


def test_with_hosted_on_and_healthy_the_hosted_model_picks_and_the_local_one_is_not_asked() -> None:
    router, rows, notes, local, hosted = build_router([PICK])
    assert router.complete("s", "u", {}) == PICK
    assert (len(calls_of(local)), len(calls_of(hosted))) == (0, 1)
    assert notes == [] and [r.provider for r in rows] == ["hosted"]


def test_with_hosted_off_nothing_hosted_happens_and_no_note_is_printed() -> None:
    router, rows, notes, local, _ = build_router([], enabled=False)
    assert router.complete("s", "u", {}) == PICK
    assert notes == [] and [r.provider for r in rows] == ["local"]


@pytest.mark.parametrize(
    "reason",
    ["parked", "rate limited", "server error", "timeout", "unreachable", "not authorised",
     "unusable reply"],
)
def test_a_hosted_failure_falls_back_to_local_with_one_line_and_a_recorded_reason(
    reason: str,
) -> None:
    router, rows, notes, _, _ = build_router(boom(reason))
    assert router.complete("s", "u", {}) == PICK
    assert len(notes) == 1 and reason in notes[0] and "local" in notes[0]
    assert [(r.provider, r.outcome, r.detail) for r in rows] == [
        ("hosted", "failed", reason),
        ("local", "ok", ""),
    ]


def test_after_a_failure_hosted_is_not_tried_again_until_the_cool_down_is_over() -> None:
    clock = Clock()
    router, _, notes, _, hosted = build_router(boom("rate limited"), clock=clock)
    router.complete("s", "u", {})
    router.complete("s", "u", {})  # the pick's own retry, a moment later
    assert len(calls_of(hosted)) == 1 and len(notes) == 1
    clock.now += 61
    router.complete("s", "u", {})
    assert len(calls_of(hosted)) == 2


def test_over_the_cap_hosted_is_skipped_and_the_skip_is_a_row() -> None:
    router, rows, notes, _, hosted = build_router([PICK], spent=Decimal(10))
    assert router.complete("s", "u", {}) == PICK
    assert len(calls_of(hosted)) == 0 and "cap" in notes[0]
    assert [(r.provider, r.outcome, r.detail) for r in rows] == [
        ("hosted", "skipped", "cap"),
        ("local", "ok", ""),
    ]


def test_a_local_failure_after_a_hosted_one_still_raises() -> None:
    def down(system: str, user: str) -> str:
        raise ModelUnavailable("ConnectError")

    router, *_ = build_router(boom("parked"), local_script=down)
    with pytest.raises(ModelUnavailable):
        router.complete("s", "u", {})


def test_a_reply_that_was_billed_but_unusable_still_counts_toward_the_month() -> None:
    def unusable(system: str, user: str) -> str:
        raise HostedUnavailable("unusable reply")

    router, rows, _, _, _ = build_router(unusable)
    router.complete("s", "u", {})
    hosted_row = rows[0]
    assert hosted_row.outcome == "failed" and hosted_row.provider == "hosted"


def test_hosted_never_receives_the_phrase_step() -> None:
    rows: list[CallRow] = []
    local_pick = FakeModel([RELEASES])
    phrase = FakeModel([SUMMARY])
    hosted_fake = FakeModel([RELEASES])

    def wrap(model: FakeModel, purpose: str, provider: str) -> Recorded:
        return Recorded(model, purpose=purpose, provider=provider, thread="t",
                        write=rows.append, price=no_cost)

    router = PickRouter(
        wrap(local_pick, "pick", "local"),
        wrap(hosted_fake, "pick", "hosted"),
        Cap(Decimal(10), lambda: Decimal(0), price=no_cost),
        lambda text: None,
    )
    jira = FileJira(ROOT / "evals" / "company" / "jira" / "search.json")
    graph = to_graph(COMPANY)
    deps = Deps(wrap(phrase, "phrase", "local"), lambda: graph, release_keys_from(COMPANY), jira,
                date(2026, 12, 11), pick_model=router)
    shown: list[str] = []
    ask(build(deps, InMemorySaver()), "what does cart-api depend on?", user="u", thread="t",
        model_name="fake", audit=lambda row: None, show=shown.append)
    assert len(hosted_fake.calls) == 1 and local_pick.calls == []
    assert hosted_fake.calls[0][1].startswith("Components:")
    assert len(phrase.calls) == 1 and "Facts:" in phrase.calls[0][1]
    assert [(r.purpose, r.provider) for r in rows] == [("pick", "hosted"), ("phrase", "local")]
