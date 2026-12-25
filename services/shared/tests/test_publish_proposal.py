# covers: SPEC-023-R1, SPEC-023-R3
"""What a publish-notes proposal is, and the one template that writes words to Jira (SPEC-023)."""

from __future__ import annotations

import pytest
from thalam_shared.proposals import (
    KIND_PUBLISH,
    MAX_DESCRIPTION_BYTES,
    STEP_PUBLISH,
    PublishNotes,
    notes_description,
    notes_hash,
)

H = notes_hash(["a"])


def test_a_publish_proposal_is_two_validated_fields_and_a_draft_number() -> None:
    p = PublishNotes("payments-gw", "3.2.1", 7, H)
    assert p.kind == KIND_PUBLISH == "publish_notes" and STEP_PUBLISH == "jira.publish_notes"
    assert p.check_run_id is None and p.watch_run_id is None
    assert p.idempotency_key == "publish_notes:payments-gw@3.2.1:notes7"
    assert p.jira_version_name == "payments-gw 3.2.1"


@pytest.mark.parametrize("bad", [("Bad Name", "3.2.1", 1, H), ("a", "3.2", 1, H),
                                 ("a", "3.2.1", 0, H), ("a;drop", "3.2.1", 1, H),
                                 ("a", "3.2.1\n", 1, H), ("a", "3.2.1", 1, "xyz"),
                                 ("a", "3.2.1", 1, H.upper())])
def test_bad_fields_are_refused(bad: tuple[str, str, int, str]) -> None:
    with pytest.raises(ValueError):
        PublishNotes(*bad)


def test_the_description_is_fixed_words_and_plain_bullets() -> None:
    text = notes_description(["Faster card capture.", "Fixes a retry bug."])
    first, *rest = text.split("\n")
    assert first.startswith("Customer release notes")
    assert rest == ["- Faster card capture.", "- Fixes a retry bug."]


def test_a_line_cannot_break_out_of_its_bullet_or_carry_control_characters() -> None:
    text = notes_description(["one\r\n- injected\x00 \u202eline", "x" * 900])
    lines = text.split("\n")
    assert len(lines) == 3  # the header and two bullets: a newline in a line became a space
    assert "\x00" not in text and "\u202e" not in text and "\r" not in text
    assert len(lines[2]) <= 402  # "- " and at most 400 characters


def test_a_long_set_is_cut_by_bytes_and_says_how_many_lines_it_left_out() -> None:
    lines = [f"Line {i} " + "é" * 300 for i in range(60)]
    text = notes_description(lines)
    assert len(text.encode("utf-8")) <= MAX_DESCRIPTION_BYTES
    assert text.rstrip().endswith("more lines not shown)")


def test_no_customer_lines_is_an_error_not_an_empty_publish() -> None:
    with pytest.raises(ValueError):
        notes_description([])
    with pytest.raises(ValueError):
        notes_description(["", "   "])


def test_the_hash_changes_with_any_line_its_order_or_where_a_word_sits() -> None:
    assert notes_hash(["a", "b"]) == notes_hash(["a", "b"])
    assert len({notes_hash(["a", "b"]), notes_hash(["b", "a"]), notes_hash(["ab"]),
                notes_hash(["a", "bc"]), notes_hash(["ab", "c"]), notes_hash([])}) == 6


def test_a_template_fallback_is_said_in_the_description() -> None:
    assert "template wording" in notes_description(["x"], template_used=True)
    assert "template wording" not in notes_description(["x"])
