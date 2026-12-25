# covers: SPEC-022-R7
"""The chat answers DORA questions from the stored history, and can change nothing (SPEC-022-R7)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from thalam_agent import dora as dora_source
from thalam_agent.dora import DoraUnavailable
from thalam_agent.lookups import Facts, run
from thalam_agent.menu import MENU, NEEDS_RELEASE, PROPOSALS, TAKES_COMPONENT, Lookup, Pick
from thalam_shared.dora import TeamDora
from thalam_shared.graph import Component, make_graph

GRAPH = make_graph([Component("payments-gw", "team-pay"), Component("cart-api", "team-shop")],
                   [], [], [])


def row(team: str, released: int = 4) -> TeamDora:
    return TeamDora(team, 28, released, 1.0, 20.0, 3, 1, 1, 0.25, True, 3, 7.5, 1, 0)


@dataclass
class Source:
    answer: list[TeamDora] | Exception

    def read(self) -> list[TeamDora]:
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def ask(source: Source | None, question: str = "how are our DORA metrics?") -> Facts:
    return run(Pick(lookup=Lookup.DORA), GRAPH, question, date(2026, 12, 25),
               lambda c, v: [], None, dora=source)  # type: ignore[arg-type]


def test_the_lookup_is_on_the_menu_and_takes_no_release_and_no_query() -> None:
    assert Lookup.DORA in MENU
    assert Lookup.DORA not in NEEDS_RELEASE and Lookup.DORA not in PROPOSALS
    assert Lookup.DORA not in TAKES_COMPONENT
    assert set(Pick.model_fields) == {"lookup", "component", "version"}  # no free-form field


def test_the_lookup_answers_from_the_function_and_is_read_only() -> None:
    found = ask(Source([row("team-pay"), row("team-shop")]))
    text = "\n".join(found.lines)
    assert found.outcome == "answered" and not found.notes
    assert "team-pay · last 28 days" in text and "team-shop · last 28 days" in text
    assert "25% (1 of 4)" in text
    source = Path(dora_source.__file__).read_text(encoding="utf-8")
    for word in (".add(", "insert(", "update(", "delete(", ".commit("):
        assert word not in source, word


def test_a_team_named_in_the_question_narrows_the_answer() -> None:
    found = ask(Source([row("team-pay"), row("team-shop")]), "DORA metrics for team-pay please")
    text = "\n".join(found.lines)
    assert "team-pay" in text and "team-shop" not in text


def test_no_source_and_a_read_failure_each_say_so() -> None:
    assert ask(None).outcome == "refused"
    assert ask(Source(DoraUnavailable())).outcome == "unavailable"
