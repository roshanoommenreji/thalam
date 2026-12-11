# covers: SPEC-003-R5
from __future__ import annotations

from thalam_agent.lookups import Facts, render


def test_facts_print_under_their_title() -> None:
    assert render(Facts("Upstream of cart-api", ("- catalog-svc",))) == (
        "Facts: Upstream of cart-api\n  - catalog-svc")


def test_control_characters_never_reach_the_terminal() -> None:
    # An escape sequence, a bell, and a right-to-left override that can make text read backwards.
    text = render(Facts("t\x1b]0;x\x07", ("a\x1b[2J‮cod.exe",)))
    assert not {"\x1b", "\x07", "‮"} & set(text)


def test_notes_are_never_printed() -> None:
    assert "secret" not in render(Facts("t", ("a",), notes=(("K-1", "secret"),)))
