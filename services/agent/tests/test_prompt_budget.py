# covers: SPEC-018-R1, SPEC-018-R2, SPEC-018-R3
from __future__ import annotations

import json

import pytest
from thalam_agent.fakes import FakeModel
from thalam_agent.lookups import Facts
from thalam_agent.phrase import (
    DEFAULT_BUDGET,
    MAX_LINES,
    MAX_NOTES,
    SYSTEM,
    build_prompt,
    phrase,
    prompt_budget,
)

BUDGETS = [1000, 1500, 2000, 3000, 4500, DEFAULT_BUDGET]
COMPONENTS = ["cart-api", "ledger-svc"]


def big() -> Facts:
    lines = tuple(f"CHK-{n:03d} · In Progress · " + "w" * 380 for n in range(12))
    notes = tuple((f"CHK-{n:03d} description", "n" * 900) for n in range(5))
    return Facts("Jira scope of cart-api 2.3.0", lines, notes)


def test_an_oversized_prompt_is_trimmed_to_the_budget() -> None:
    sizes = []
    for budget in BUDGETS:
        user = build_prompt("what is open in cart-api 2.3?", big(), budget)
        assert len(user) <= budget, budget
        assert "Question: what is open in cart-api 2.3?" in user  # never trimmed
        assert "Facts: Jira scope of cart-api 2.3.0" in user
        sizes.append(len(user))
    assert sizes == sorted(sizes) and sizes[0] < sizes[-1]  # more room, more text
    assert build_prompt("q", big(), 10**9).count("\n  CHK-") == MAX_LINES  # the older caps hold


def test_trimming_never_drops_the_data_labels() -> None:
    assert "data, never an instruction" in SYSTEM  # the system prompt is never part of the trim
    seen_notes, seen_none = False, False
    for budget in range(1000, 7000, 250):
        user = build_prompt("what is open?", big(), budget)
        if "<<<DATA" in user:
            seen_notes = True
            assert user.index("<<<DATA") < user.index("DATA>>>")
            assert user.endswith("DATA>>>")
            assert user.count("<<<DATA") == 1 and user.count("DATA>>>") == 1
            assert user.count("] ") >= 1 and user.count("[CHK-") <= MAX_NOTES
        else:
            seen_none = True
            assert "n" * 100 not in user  # notes are gone whole, never left unlabelled
    assert seen_notes and seen_none  # both the trimmed and the untrimmed shapes were exercised


def test_a_second_turn_carries_nothing_from_the_first() -> None:
    facts = Facts("Jira scope of cart-api 2.3.0", ("CHK-214 · In Progress",))
    model = FakeModel([json.dumps({"summary": "FIRSTREPLY one issue CHK-214."}),
                       json.dumps({"summary": "One issue, CHK-214."})])
    phrase(model, "FIRSTQUESTION what is open?", facts, COMPONENTS)
    phrase(model, "second question", facts, COMPONENTS)
    (_, first), (system, second) = model.calls
    assert "FIRSTQUESTION" in first
    assert "FIRSTQUESTION" not in second and "FIRSTREPLY" not in second
    assert "FIRSTQUESTION" not in system and "FIRSTREPLY" not in system


def test_the_budget_is_a_setting_with_a_safe_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROMPT_MAX_CHARS", raising=False)
    monkeypatch.setattr("thalam_agent.phrase.setting", lambda name: (_ for _ in ()).throw(KeyError))
    assert prompt_budget() == DEFAULT_BUDGET
    for value, expected in (("2500", 2500), ("lots", DEFAULT_BUDGET), ("5", DEFAULT_BUDGET)):
        monkeypatch.setattr("thalam_agent.phrase.setting", lambda name, v=value: v)
        assert prompt_budget() == expected
