"""The chat answers from the latest stored watch, with its age, and never runs one
(SPEC-011-R13)."""
# covers: SPEC-011-R13

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import Connection, text
from thalam_agent.lookups import Facts, run
from thalam_agent.menu import MENU, NEEDS_RELEASE, PROPOSALS, Lookup, Pick
from thalam_agent.watches import PostgresWatches, Watched, WatchUnavailable
from thalam_shared.graph import Component, Release, make_graph

GRAPH = make_graph([Component("payments-gw", "team-a")], [],
                   [Release("payments-gw", "3.3.0", "verifying",
                            (date(2026, 12, 15), date(2026, 12, 15)))], [])
SIGNALS = (("errors", 0.01, 0.12, "fail"), ("traffic", 50.0, 50.0, "pass"))


@dataclass
class Source:
    answer: Watched | None | Exception = None

    def latest(self, component: str, version: str) -> Watched | None:
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def ask(source: Source | None) -> Facts:
    return run(Pick(lookup=Lookup.WATCH, component="payments-gw", version="3.3.0"), GRAPH,
               "how is it doing?", date(2026, 12, 15), lambda c, v: [], None,  # type: ignore[arg-type]
               watches=source)


def test_the_lookup_is_on_the_menu_and_reads_one_release() -> None:
    assert Lookup.WATCH in MENU and Lookup.WATCH in NEEDS_RELEASE
    assert Lookup.WATCH not in PROPOSALS


def test_the_answer_is_the_verdict_its_age_and_the_numbers() -> None:
    found = ask(Source(Watched(7, "degraded", 12, SIGNALS)))
    assert found.lines[0] == ("post-release watch of payments-gw 3.3.0: degraded "
                              "(watch run 7, 12 min old)")
    assert "errors: 1.0% before, 12.0% after, OUTSIDE limits" in found.lines
    assert any("person" in line for line in found.lines)
    assert found.outcome == "answered" and not found.notes


def test_no_watch_no_source_and_a_read_failure_each_say_so() -> None:
    assert "no watch has run" in ask(Source(None)).lines[0]
    assert ask(None).outcome == "refused"
    assert ask(Source(WatchUnavailable())).outcome == "unavailable"


def test_the_agent_role_reads_the_latest_watch_and_cannot_write_one(db: Any,
                                                                    as_role: Any) -> None:
    as_role(None)
    db.execute(text("INSERT INTO component (name, owner, type, lifecycle, description)"
                    " VALUES ('payments-gw', 't', 'service', 'production', '')"))
    db.execute(text("INSERT INTO release (component_id, version) SELECT id, '3.3.0'"
                    " FROM component"))
    deployment = db.execute(text("INSERT INTO deployment (release_id, deployed_by)"
                                 " SELECT id, 'x' FROM release RETURNING id")).scalar_one()
    for verdict, age in (("degraded", "30 minutes"), ("healthy", "3 minutes")):
        run_id = db.execute(text(
            "INSERT INTO watch_run (deployment_id, verdict, window_minutes, at) VALUES (:d, :v,"
            " 15, now() - CAST(:a AS interval)) RETURNING id"),
            {"d": deployment, "v": verdict, "a": age}).scalar_one()
    for name in ("saturation", "errors"):
        db.execute(text("INSERT INTO watch_signal (watch_run_id, name, baseline, observed, result)"
                        " VALUES (:r, :n, 0.1, 0.1, 'pass')"), {"r": run_id, "n": name})
    as_role("thalam_agent")
    connection = db.connection()

    @contextmanager
    def connect() -> Iterator[Connection]:
        yield connection

    reader: Callable[..., Any] = connect
    found = PostgresWatches(reader).latest("payments-gw", "3.3.0")
    assert found is not None and (found.run_id, found.verdict) == (run_id, "healthy")
    assert [s[0] for s in found.signals] == ["errors", "saturation"]
    assert PostgresWatches(reader).latest("payments-gw", "9.9.9") is None
    assert not connection.execute(text(
        "SELECT has_table_privilege('watch_run', 'INSERT')")).scalar_one()
