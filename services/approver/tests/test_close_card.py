"""The close card: the watch run and its four signals as numbers, and words that say what an
approval does, including that a rollback is a person's to do (SPEC-011-R7, R13)."""
# covers: SPEC-011-R7

from __future__ import annotations

import json
from typing import Any

import pytest
from sqlalchemy import text
from thalam_approver import card, store
from thalam_shared.outcomes import CLOSE_WORDS, ISSUES_WORDS, words_for
from thalam_shared.proposals import KIND_CLOSE, KIND_CLOSE_ISSUES

SIGNALS = (("errors", 0.01, 0.12, "fail"), ("latency", 0.2, 0.5, "fail"),
           ("traffic", 50.0, 50.0, "pass"), ("saturation", 0.4, None, "unknown"))


def test_a_healthy_card_says_what_closing_does() -> None:
    watch = card.CloseCard(KIND_CLOSE, 7, 3, SIGNALS)
    blocks, _ = card.open_card(9, "payments-gw", "3.3.0", "ask", "watch", 0, close=watch)
    flat = json.dumps(blocks)
    assert "watch run `7`" in flat and "3 min old when filed" in flat
    assert "errors: 1.0% before, 12.0% after, OUTSIDE limits" in flat
    assert "p95 latency: 0.20 s before, 0.50 s after" in flat
    assert "saturation: 40.0% before, no data after, NOT MEASURED" in flat
    assert "as successful and marks the Jira version released" in flat
    assert [e["value"] for b in blocks if b["type"] == "actions" for e in b["elements"]] == [
        "9", "9"]


def test_a_degraded_card_says_the_rollback_is_for_a_person() -> None:
    watch = card.CloseCard(KIND_CLOSE_ISSUES, 7, 0, SIGNALS)
    blocks, _ = card.open_card(9, "payments-gw", "3.3.0", "ask", "watch", 0, close=watch)
    flat = json.dumps(blocks)
    assert "successful with issues" in flat
    assert "rolling back is for a person to do" in flat


@pytest.mark.parametrize("args", [
    ("release_go", 7, 0, SIGNALS), (KIND_CLOSE, 0, 0, SIGNALS), (KIND_CLOSE, 7, -1, SIGNALS),
    (KIND_CLOSE, 7, 0, (("errors <!here>", 0.0, 0.0, "pass"),)),
    (KIND_CLOSE, 7, 0, (("errors", 0.0, 0.0, "see http://x"),))])
def test_a_close_card_refuses_anything_unvalidated(args: tuple[Any, ...]) -> None:
    with pytest.raises(ValueError):
        card.CloseCard(*args)


@pytest.mark.parametrize(("kind", "table"), [(KIND_CLOSE, CLOSE_WORDS),
                                             (KIND_CLOSE_ISSUES, ISSUES_WORDS)])
def test_the_final_and_denied_cards_speak_of_closing(kind: str, table: dict[str, str]) -> None:
    assert words_for(kind) == table
    for result, words in table.items():
        assert words in card.final_card(9, "payments-gw", "3.3.0", result, kind)[1]
        assert "created" not in words
    denied, _ = card.decided_card(9, "payments-gw", "3.3.0", "deny", "alice", kind)
    assert "Nothing will be closed" in json.dumps(denied)


def test_open_work_carries_the_watch_run_and_its_signals(db: Any, as_role: Any) -> None:
    as_role(None)
    db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                    " VALUES ('payments-gw', 't', 'service', 'production', '')"))
    db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.3.0'"
                    " FROM component"))
    deployment = db.execute(text("INSERT INTO deployment (release_id, deployed_by)"
                                 " SELECT id, 'x' FROM release RETURNING id")).scalar_one()
    run = db.execute(text(
        "INSERT INTO watch_run (deployment_id, verdict, window_minutes, at) VALUES (:d,"
        " 'degraded', 15, now() - interval '4 minutes') RETURNING id"),
        {"d": deployment}).scalar_one()
    for name, baseline, observed, result in reversed(SIGNALS):
        db.execute(text("INSERT INTO watch_signal (watch_run_id, name, baseline, observed, result)"
                        " VALUES (:r, :n, :b, :o, :s)"),
                   {"r": run, "n": name, "b": baseline, "o": observed, "s": result})
    db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, watch_run_id) VALUES ('release_close_issues',"
        " 'payments-gw', '3.3.0', 'k-1', 'roshan', 'watch', 'ask', '', 'pending', :r)"),
        {"r": run})
    as_role("thalam_approver")
    (w,) = store.open_work(db.connection(), 240)
    assert (w.watch_run_id, w.signals) == (run, SIGNALS)
    assert w.run_age is not None and 3 <= w.run_age <= 5
