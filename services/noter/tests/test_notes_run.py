"""One draft: facts, wording, three renderings, one transaction (SPEC-010-R9, R11)."""
# covers: SPEC-010-R9, SPEC-010-R11

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from noter_cases import DownModel, Jira, item, pr, release
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from thalam_agent.fakes import FakeModel
from thalam_noter import report, run
from thalam_noter.model import Draft, FactSet, Line

REPLY = json.dumps({"lines": [
    {"text": "Refund rounding is fixed.", "cites": ["jira:FIN-411"]},
    {"text": "Failed captures are retried.", "cites": ["pr:payments-gw#212"]}]})


def _notes(db: Session, model: object = None, jira: Jira | None = None) -> run.Notes:
    @contextmanager
    def begin() -> Iterator[Connection]:
        yield db.connection()

    return run.Notes(begin, jira if jira is not None else Jira(),
                     model if model is not None else FakeModel([REPLY]))  # type: ignore[arg-type]


def _seed(db: Session) -> None:
    rid = release(db)
    item(db, rid, "FIN-411", "Fix rounding on refunds")
    pr(db, rid, "payments-gw#212", "Retry failed captures")


def test_a_run_stores_one_draft_with_all_three_audiences_and_cites(db: Session) -> None:
    _seed(db)
    got = run.run_notes(_notes(db), "payments-gw", "3.2.1", "tester")
    audiences = {a for (a,) in db.execute(text(
        "SELECT DISTINCT audience FROM release_note_line WHERE notes_id = :n"),
        {"n": got.notes_id})}
    assert audiences == {"engineering", "customer", "cab"}
    bare = db.execute(text(
        "SELECT count(*) FROM release_note_line l WHERE NOT EXISTS"
        " (SELECT 1 FROM release_note_cite c WHERE c.line_id = l.id)")).scalar_one()
    assert bare == 0, "a stored line with no cite"
    row = db.execute(text("SELECT source_jira, source_prs, drafted_by, lines_total, lines_fallback"
                          " FROM release_notes")).one()
    assert (row.source_jira, row.source_prs, row.drafted_by) == ("live", "seeded", "model")
    lines = db.execute(text("SELECT count(*) FROM release_note_line")).scalar_one()
    assert row.lines_total == lines


def test_a_second_run_is_a_second_draft_and_the_first_is_untouched(db: Session) -> None:
    _seed(db)
    first = run.run_notes(_notes(db), "payments-gw", "3.2.1", "tester")
    before = db.execute(text("SELECT count(*) FROM release_note_line WHERE notes_id = :n"),
                        {"n": first.notes_id}).scalar_one()
    second = run.run_notes(_notes(db, FakeModel([REPLY])), "payments-gw", "3.2.1", "tester")
    assert second.notes_id != first.notes_id
    assert db.execute(text("SELECT count(*) FROM release_note_line WHERE notes_id = :n"),
                      {"n": first.notes_id}).scalar_one() == before


def test_a_model_that_is_down_still_stores_a_template_draft(db: Session) -> None:
    _seed(db)
    got = run.run_notes(_notes(db, DownModel()), "payments-gw", "3.2.1", "tester")
    assert got.draft.drafted_by == "template"
    assert db.execute(text("SELECT drafted_by FROM release_notes")).scalar_one() == "template"


def test_an_unknown_release_stores_nothing(db: Session) -> None:
    _seed(db)
    with pytest.raises(run.UnknownRelease):
        run.run_notes(_notes(db), "payments-gw", "9.9.9", "tester")
    assert db.execute(text("SELECT count(*) FROM release_notes")).scalar_one() == 0


def test_the_report_says_what_wrote_it_and_where_the_facts_came_from(db: Session) -> None:
    _seed(db)
    out = "\n".join(report.render(run.run_notes(_notes(db), "payments-gw", "3.2.1", "tester")))
    assert "jira live, prs seeded, drafted by model" in out
    assert "pull requests are seeded" in out
    assert "Engineering changelog:" in out and "Customer notes:" in out and "CAB summary:" in out


def test_the_cab_summary_reads_the_latest_readiness_run(db: Session) -> None:
    rid = release(db)
    item(db, rid, "FIN-411", "Fix rounding")
    db.execute(text("INSERT INTO check_run (release_id, verdict, source, requested_by)"
                    " VALUES (:r, 'no-go', 'seeded', 't')"), {"r": rid})
    db.execute(text(
        "INSERT INTO check_result (check_run_id, name, severity, result, reason, evidence)"
        " SELECT id, 'scope_done', 'blocking', 'fail', 'open_items', 'FIN-411' FROM check_run"))
    db.execute(text(
        "INSERT INTO check_result (check_run_id, name, severity, result, reason, evidence)"
        " SELECT id, 'change_approved', 'blocking', 'pass', 'ok', 'CHG0030008' FROM check_run"))
    got = run.run_notes(_notes(db), "payments-gw", "3.2.1", "tester")
    first, second = got.rendered["cab"][:2]
    assert "no-go" in first.text and "scope_done" in first.text
    assert second.text == "Change CHG0030008."
    assert first.cites[0].startswith("check:")


def test_types_line_up() -> None:
    assert Line("x", ("jira:FIN-1",), False) and Draft((), "template", ()) and FactSet
