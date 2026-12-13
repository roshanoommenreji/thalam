# covers: SPEC-003-R11
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import text
from sqlalchemy.orm import Session
from thalam_agent.chat import AuditFailed
from thalam_agent.fakes import FakeModel
from thalam_agent.fakes import ask_open as ask
from thalam_agent.flow import Deps, build
from thalam_agent.model import ModelUnavailable
from thalam_agent.store import AuditRow, insert_audit
from thalam_shared.graph import make_graph

EMPTY = make_graph([], [], [])
NONE = json.dumps({"lookup": "none", "component": "", "version": ""})
RELEASES = json.dumps({"lookup": "releases", "component": "", "version": ""})
SUMMARY = json.dumps({"summary": "nothing is in flight."})


def app_with(model: FakeModel):  # type: ignore[no-untyped-def]
    return build(Deps(model, lambda: EMPTY, lambda c, v: [], None,  # type: ignore[arg-type]
                      date(2026, 12, 11)), InMemorySaver())


def test_a_refused_turn_writes_one_row_with_the_question_cleaned() -> None:
    rows: list[AuditRow] = []
    ask(app_with(FakeModel([NONE])), "hi\x1b[2J", user="u", thread="t", model_name="fake",
        audit=rows.append, show=lambda text: None)
    assert len(rows) == 1
    assert (rows[0].actor, rows[0].thread, rows[0].lookup, rows[0].outcome) == (
        "u", "t", "none", "refused")
    assert "\x1b" not in rows[0].question


def test_an_answered_turn_writes_a_row_for_the_facts_then_one_for_the_summary() -> None:
    rows: list[AuditRow] = []
    ask(app_with(FakeModel([RELEASES, SUMMARY])), "what is going out?", user="u", thread="t",
        model_name="fake", audit=rows.append, show=lambda text: None)
    assert [(r.outcome, r.verdict) for r in rows] == [("answered", "-"), ("answered", "kept")]


def test_no_row_for_the_facts_means_nothing_is_shown() -> None:
    def broken(row: AuditRow) -> None:
        raise OSError("disk")

    shown: list[str] = []
    with pytest.raises(AuditFailed):
        ask(app_with(FakeModel([NONE])), "hi", user="u", thread="t", model_name="fake",
            audit=broken, show=shown.append)
    assert shown == []


def test_no_row_for_the_summary_means_the_facts_stay_and_the_summary_is_not_shown() -> None:
    calls = 0

    def second_fails(row: AuditRow) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disk")

    shown: list[str] = []
    with pytest.raises(AuditFailed):
        ask(app_with(FakeModel([RELEASES, SUMMARY])), "what is going out?", user="u",
            thread="t", model_name="fake", audit=second_fails, show=shown.append)
    assert len(shown) == 1 and shown[0].startswith("Facts:")


def test_a_turn_the_model_could_not_pick_is_recorded_and_raises() -> None:
    def down(system: str, user: str) -> str:
        raise ModelUnavailable("down")

    rows: list[AuditRow] = []
    shown: list[str] = []
    with pytest.raises(ModelUnavailable):
        ask(app_with(FakeModel(down)), "hi", user="u", thread="t", model_name="fake",
            audit=rows.append, show=shown.append)
    assert [r.outcome for r in rows] == ["unavailable"] and shown == []


def test_a_model_that_goes_down_while_wording_leaves_the_facts_and_a_notice() -> None:
    def script(system: str, user: str) -> str:
        if "Facts:" in user:
            raise ModelUnavailable("down")
        return RELEASES

    rows: list[AuditRow] = []
    shown: list[str] = []
    reply = ask(app_with(FakeModel(script)), "what is going out?", user="u", thread="t",
                model_name="fake", audit=rows.append, show=shown.append)
    assert shown[0].startswith("Facts:")
    assert shown[1].startswith("(model summary dropped: model unavailable")
    assert [r.verdict for r in rows] == ["-", "dropped: model unavailable"]
    assert reply.summary == ""


def test_the_agent_appends_and_cannot_read_back(as_role: Callable[[str | None], Session]) -> None:
    db = as_role("thalam_agent")
    insert_audit(db.connection(),
                 AuditRow("u", "t", "q", "none", "", "", "refused", "-", "fake"))
    as_role(None)
    assert db.execute(text("SELECT count(*) FROM audit_event")).scalar_one() == 1
