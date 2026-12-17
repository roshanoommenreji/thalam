"""Who may approve, when four-eyes may be off, and the three timings (SPEC-008-R3, R4, R7)."""
# covers: SPEC-008-R3, SPEC-008-R4, SPEC-008-R7

from __future__ import annotations

import pytest
from thalam_shared.approval import (
    FOUR_EYES_OFF,
    REASON_APPROVED,
    REASON_DENIED,
    Approvers,
    Timings,
    four_eyes_note,
    four_eyes_on,
    reason_for,
)


def test_parse_maps_slack_ids_to_logins() -> None:
    approvers = Approvers.parse("U123ABC=alice,U456DEF=bob@example.com")
    assert not approvers.empty and approvers.problem == ""
    assert approvers.login_for("U123ABC") == "alice"
    assert approvers.login_for("U456DEF") == "bob@example.com"
    assert approvers.login_for("U999ZZZ") is None


@pytest.mark.parametrize("raw", [
    "", "   ", "U123", "U123=", "=alice", "u123=alice", "U1=alice", "U123ABC=a b",
    "U123ABC=alice,U123ABC=bob", "U123ABC=al:ice", "U123ABC=alice,oops",
    "U123ABC=" + "x" * 81,
])
def test_a_malformed_list_admits_nobody_and_says_why(raw: str) -> None:
    approvers = Approvers.parse(raw)
    assert approvers.empty and approvers.problem
    assert approvers.login_for("U123ABC") is None


def test_one_bad_pair_spoils_the_whole_list() -> None:
    approvers = Approvers.parse("U123ABC=alice,not-a-pair")
    assert approvers.empty and approvers.login_for("U123ABC") is None


def test_spaces_around_pairs_are_fine() -> None:
    assert Approvers.parse(" U123ABC=alice , U456DEF=bob ").login_for("U456DEF") == "bob"


def test_four_eyes_is_on_by_default() -> None:
    assert four_eyes_on(setting="", env="") is True
    assert four_eyes_on(setting="on", env="local") is True
    assert four_eyes_on(setting="nonsense", env="local") is True


@pytest.mark.parametrize("env", ["", "local", "LOCAL"])
def test_four_eyes_goes_off_only_when_local(env: str) -> None:
    assert four_eyes_on(setting="off", env=env) is False
    assert four_eyes_on(setting="OFF", env=env) is False


@pytest.mark.parametrize("env", ["staging", "prod", "production", "local ", "dev"])
def test_the_off_switch_is_ignored_anywhere_else(env: str) -> None:
    assert four_eyes_on(setting="off", env=env) is True
    assert "ignored" in four_eyes_note(setting="off", env=env)


def test_the_note_says_nothing_when_nothing_is_odd() -> None:
    assert four_eyes_note(setting="", env="local") == ""
    assert "off" in four_eyes_note(setting="off", env="local")


def test_timings_hold_when_in_order() -> None:
    assert Timings.from_values("5", "20", 240) == Timings(5, 20, 240)
    assert Timings.from_values("", "", 240) == Timings(15, 30, 240)


@pytest.mark.parametrize("bad", [
    ("30", "15", 240),   # escalate before reminder
    ("15", "15", 240),   # equal
    ("0", "30", 240),    # not above zero
    ("-1", "30", 240),
    ("15", "30", 20),    # expiry before the louder message
    ("15", "30", 30),    # expiry equal to it
    ("x", "30", 240),    # not a number
    ("15", "", 240),     # one blank, one set: all three fall back together
])
def test_broken_timings_all_fall_back_to_the_defaults(bad: tuple[str, str, int]) -> None:
    assert Timings.from_values(*bad) == Timings(15, 30, bad[2])


def test_a_broken_expiry_itself_cannot_be_rescued_here() -> None:
    with pytest.raises(ValueError):
        Timings.from_values("15", "30", 0)


def test_the_reasons_are_fixed_words() -> None:
    assert reason_for("approve", same_person_four_eyes_off=False) == REASON_APPROVED
    assert reason_for("deny", same_person_four_eyes_off=False) == REASON_DENIED
    assert reason_for("approve", same_person_four_eyes_off=True) == (
        f"{REASON_APPROVED}; {FOUR_EYES_OFF}")
    assert reason_for("deny", same_person_four_eyes_off=True) == (
        f"{REASON_DENIED}; {FOUR_EYES_OFF}")
    assert FOUR_EYES_OFF == "four-eyes off"


# covers: SPEC-008-R3, SPEC-008-R4
def test_one_person_may_have_several_identities() -> None:
    parsed = Approvers.parse("U0AAA=alice+11111111-aaaa-bbbb-cccc-ddddeeeeffff,U0BBB=bob")
    assert parsed.login_for("U0AAA") == "alice"  # the first one is who a decision is recorded as
    assert parsed.other_identities("U0AAA") == {"11111111-aaaa-bbbb-cccc-ddddeeeeffff"}
    assert parsed.other_identities("U0BBB") == frozenset()
    assert parsed.other_identities("U0ZZZ") == frozenset()


@pytest.mark.parametrize("raw", ["U0AAA=alice+", "U0AAA=+alice", "U0AAA=alice+bad name",
                                 "U0AAA=alice++x", "U0AAA=alice+x:y"])
def test_a_bad_extra_identity_spoils_the_whole_list(raw: str) -> None:
    assert Approvers.parse(raw).empty and Approvers.parse(raw).problem
