"""The go / no-go card: the run, its age and its blocking failures in fixed words, buttons that
still carry only a number, and outcome words that say nothing was released (SPEC-009-R12)."""
# covers: SPEC-009-R9, SPEC-009-R12

from __future__ import annotations

import json
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from thalam_approver import card, store
from thalam_shared.outcomes import GO_WORDS
from thalam_shared.proposals import KIND_GO, KIND_NO_GO


def _buttons(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for b in blocks if b["type"] == "actions" for e in b["elements"]]


def test_a_go_card_names_the_run_its_age_and_the_failures_and_says_nothing_is_released() -> None:
    go = card.GoCard(KIND_GO, 41, 12, 0)
    blocks, text_ = card.open_card(409, "payments-gw", "3.3.0", "ask", "alice", 0, go)
    flat = json.dumps(blocks)
    assert "a *go* decision" in flat and "readiness run `41`" in flat
    assert "12 min old when filed" in flat and "0 blocking checks not passing" in flat
    assert "nothing is released or changed" in flat
    assert "Jira version" not in flat  # not the release-records card
    assert "409" in text_


def test_a_no_go_card_and_a_single_failure_read_correctly() -> None:
    blocks, _ = card.open_card(7, "payments-gw", "3.3.0", "ask", "alice", 0,
                               card.GoCard(KIND_NO_GO, 3, 0, 1))
    flat = json.dumps(blocks)
    assert "a *no-go* decision" in flat and "1 blocking check not passing" in flat


def test_the_buttons_still_carry_only_the_proposal_number() -> None:
    blocks, _ = card.open_card(409, "payments-gw", "3.3.0", "ask", "alice", 0,
                               card.GoCard(KIND_GO, 41, 5, 0))
    assert [b["value"] for b in _buttons(blocks)] == ["409", "409"]
    for button in _buttons(blocks):
        assert set(button) <= {"type", "action_id", "value", "text", "style"}


@pytest.mark.parametrize("args", [
    ("release_records", 1, 0, 0), (KIND_GO, 0, 0, 0), (KIND_GO, 1, -1, 0), (KIND_GO, 1, 0, -1)])
def test_a_go_card_refuses_anything_unvalidated(args: tuple[Any, ...]) -> None:
    with pytest.raises(ValueError):
        card.GoCard(*args)


@pytest.mark.parametrize("result", sorted(GO_WORDS))
def test_the_final_go_card_uses_the_go_words(result: str) -> None:
    blocks, plain = card.final_card(409, "payments-gw", "3.3.0", result, KIND_GO)
    assert GO_WORDS[result] in json.dumps(blocks) and GO_WORDS[result] in plain
    assert "Jira version" not in plain


def test_a_denied_go_says_nothing_will_be_recorded() -> None:
    _, plain = card.decided_card(409, "payments-gw", "3.3.0", "deny", "alice", KIND_GO)
    blocks, _ = card.decided_card(409, "payments-gw", "3.3.0", "deny", "alice", KIND_GO)
    assert "Nothing will be recorded" in json.dumps(blocks) and "denied" in plain
    created, _ = card.decided_card(409, "payments-gw", "3.3.0", "deny", "alice")
    assert "Nothing will be created" in json.dumps(created)  # unchanged for release records


def test_open_work_carries_the_run_its_age_and_the_blocking_count(
        db: Session, as_role: Any) -> None:
    as_role(None)
    db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                    " VALUES ('payments-gw', 't', 'service', 'production', '')"
                    " ON CONFLICT DO NOTHING"))
    db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.3.0' FROM component"
                    " WHERE name = 'payments-gw' ON CONFLICT DO NOTHING"))
    run = db.execute(text("INSERT INTO check_run (release_id, verdict, source, requested_by, at)"
                          " SELECT id, 'no-go', 'seeded', 'x', now() - interval '20 minutes'"
                          " FROM release RETURNING id")).scalar_one()
    for name, severity, result in (("ci_green", "blocking", "fail"),
                                   ("scope_done", "blocking", "unknown"),
                                   ("sbom_present", "advisory", "fail"),
                                   ("image_signed", "advisory", "pass")):
        db.execute(text("INSERT INTO check_result (check_run_id, name, severity, result, reason,"
                        " evidence) VALUES (:i, :n, :s, :r, 'ok', '')"),
                   {"i": run, "n": name, "s": severity, "r": result})
    db.execute(text(
        "INSERT INTO proposal (kind, component, version, idempotency_key, filed_by, thread,"
        " policy_class, reason, status, check_run_id) VALUES ('release_no_go', 'payments-gw',"
        " '3.3.0', 'k-1', 'roshan', 't', 'ask', '', 'pending', :r)"), {"r": run})
    as_role("thalam_approver")
    work = store.open_work(db.connection(), 240)
    assert len(work) == 1
    (w,) = work
    assert (w.kind, w.check_run_id, w.blocking) == (KIND_NO_GO, run, 2)
    assert w.run_age is not None and 19 <= w.run_age <= 21
