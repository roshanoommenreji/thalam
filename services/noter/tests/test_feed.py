"""`make calendar` writes a valid feed and prints the digest from one graph (SPEC-010-R11,
R12, R13)."""
# covers: SPEC-010-R11, SPEC-010-R12, SPEC-010-R13

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session
from thalam_noter import feed
from thalam_shared.graph import Component, Graph, Release, Window, make_graph
from thalam_shared.graph_read import load_graph

GRAPH = make_graph(
    [Component("payments-gw", "pay")], [],
    [Release("payments-gw", "3.2.1", "planned", (date(2026, 12, 15), date(2026, 12, 15)))],
    [Window("year-end freeze", "freeze", date(2026, 12, 19), date(2027, 1, 4))])


@contextmanager
def _source() -> Iterator[Graph]:
    yield GRAPH


def test_the_feed_and_the_digest_come_from_the_same_graph(tmp_path: Path) -> None:
    lines = feed.write(GRAPH, tmp_path / "c.ics", datetime(2026, 12, 17, tzinfo=UTC),
                       date(2026, 12, 17))
    text = (tmp_path / "c.ics").read_bytes().decode("utf-8")
    assert "Release payments-gw 3.2.1 (planned)" in text
    assert "Tue 2026-12-15: payments-gw 3.2.1 (planned)" in lines  # the week starts on a Monday
    assert lines[0] == "Release calendar, 2026-12-14 to 2026-12-20"


def test_main_writes_the_file_and_exits_zero(tmp_path: Path,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "out.ics"
    assert feed.main([str(target), "--today", "2026-12-17"], graph_source=_source) == 0
    assert target.read_bytes().startswith(b"BEGIN:VCALENDAR\r\n")
    assert "wrote" in capsys.readouterr().out


def test_a_file_that_is_not_ics_is_refused_before_anything_is_read(tmp_path: Path) -> None:
    assert feed.main([str(tmp_path / "out.txt")]) == 2


def test_the_noter_role_can_read_the_graph_the_feed_needs(db: Session, as_role) -> None:  # type: ignore[no-untyped-def]
    as_role("thalam_noter")
    assert load_graph(db).releases == ()
    as_role(None)


def test_monday() -> None:
    assert feed.monday(date(2026, 12, 17)) == date(2026, 12, 14)
    assert feed.monday(date(2026, 12, 14)) == date(2026, 12, 14)
    assert feed.monday(date(2026, 12, 20)) == date(2026, 12, 14)
