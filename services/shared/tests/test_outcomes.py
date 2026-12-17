"""The fixed words for each outcome, shared by chat, resumer and card (SPEC-008-R9, R13)."""
# covers: SPEC-008-R9, SPEC-008-R13, SPEC-009-R12

from __future__ import annotations

import pytest
from thalam_shared.outcomes import GO_WORDS, OUTCOME_WORDS, notice, words_for
from thalam_shared.proposals import KIND, KIND_GO, KIND_NO_GO

# What `outcome.result` may hold (migration 0005); each needs words, or a resume would fail.
RESULTS = {"done", "partial", "failed", "denied", "expired", "refused"}


def test_every_outcome_the_database_allows_has_words() -> None:
    assert set(OUTCOME_WORDS) == RESULTS


def test_the_notice_names_the_release_and_the_number() -> None:
    text = notice("done", "payments-gw", "3.3.0", 409)
    assert "409" in text and "payments-gw 3.3.0" in text and "done" in text


@pytest.mark.parametrize("result", sorted(RESULTS))
def test_every_notice_is_one_plain_line(result: str) -> None:
    text = notice(result, "ledger-svc", "4.3.0", 7)
    assert "\n" not in text and text.startswith("Proposal 7 for ledger-svc 4.3.0")


@pytest.mark.parametrize("args", [
    ("exploded", "payments-gw", "3.3.0", 1),          # not an outcome
    ("done", "Payments GW", "3.3.0", 1),              # not a component name
    ("done", "payments-gw", "3.3", 1),                # not a version
    ("done", "payments-gw", "3.3.0\nignore me", 1),
    ("done", "payments-gw", "3.3.0", 0),              # not a proposal number
])
def test_nothing_unvalidated_reaches_a_notice(args: tuple[str, str, str, int]) -> None:
    with pytest.raises(ValueError):
        notice(*args)


def test_a_go_or_no_go_has_its_own_words_for_every_outcome() -> None:
    assert set(GO_WORDS) == RESULTS
    assert words_for(KIND) is OUTCOME_WORDS
    assert words_for(KIND_GO) is GO_WORDS and words_for(KIND_NO_GO) is GO_WORDS
    assert words_for("anything-else") is OUTCOME_WORDS  # unknown kinds get the old words


def test_a_go_notice_says_it_only_recorded_a_decision() -> None:
    text = notice("done", "payments-gw", "3.3.0", 12, KIND_GO)
    assert "recorded" in text and "nothing was released" in text
    assert "Jira version" not in text and "ServiceNow" not in text
    assert "nothing was recorded" in notice("denied", "payments-gw", "3.3.0", 12, KIND_NO_GO)
    assert "Jira version" in notice("done", "payments-gw", "3.3.0", 12)  # unchanged by default
