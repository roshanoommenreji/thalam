"""The fixed words for each outcome, shared by chat, resumer and card (SPEC-008-R9, R13)."""
# covers: SPEC-008-R9, SPEC-008-R13

from __future__ import annotations

import pytest
from thalam_shared.outcomes import OUTCOME_WORDS, notice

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
