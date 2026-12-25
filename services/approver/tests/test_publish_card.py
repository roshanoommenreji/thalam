# covers: SPEC-023-R6
"""The approval card for a publish names the draft and its hash, and says what approving does
(SPEC-023-R2, R6)."""

from __future__ import annotations

import pytest
from thalam_approver.card import PublishCard, decided_card, final_card, open_card
from thalam_shared.proposals import KIND_PUBLISH, notes_hash

H = notes_hash(["a"])


def test_the_card_names_the_draft_and_the_start_of_its_hash() -> None:
    blocks, fallback = open_card(4, "payments-gw", "3.3.0", "ask", "roshan", 2,
                                 publish=PublishCard(7, H))
    text = blocks[0]["text"]["text"]
    assert "draft `7`" in text and H[:12] in text and H not in text
    assert "a Jira version and a ServiceNow change" not in text
    assert "nothing else is changed" in text and "proposal 4" in fallback


@pytest.mark.parametrize("bad", [(0, H), (1, "xyz"), (1, H.upper())])
def test_a_bad_draft_or_hash_is_refused(bad: tuple[int, str]) -> None:
    with pytest.raises(ValueError):
        PublishCard(*bad)


def test_deny_and_final_words_say_published_not_created() -> None:
    blocks, _ = decided_card(4, "payments-gw", "3.3.0", "deny", "priya", KIND_PUBLISH)
    assert "Nothing will be published" in blocks[0]["text"]["text"]
    final, _ = final_card(4, "payments-gw", "3.3.0", "refused", KIND_PUBLISH)
    assert "nothing was published" in final[0]["text"]["text"]
