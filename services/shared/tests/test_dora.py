# covers: SPEC-022-R1, SPEC-022-R2, SPEC-022-R3, SPEC-022-R4, SPEC-022-R5, SPEC-022-R6
"""DORA's four metrics from the rows Thalam already keeps (SPEC-022). Pure: no database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from thalam_shared import dora
from thalam_shared.dora import History, compute, render

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


def h(component: str, version: str, team: str, *, scoped: float | None = None,
      released: float | None = None, rolled_back: float | None = None,
      watches: tuple[tuple[float, str], ...] = ()) -> History:
    """Times are hours before NOW."""
    def at(hours: float) -> datetime:
        return NOW - timedelta(hours=hours)

    events = []
    if scoped is not None:
        events.append((at(scoped), "scoped"))
    if released is not None:
        events.append((at(released), "released"))
    if rolled_back is not None:
        events.append((at(rolled_back), "rolled_back"))
    return History(component, version, team, tuple(sorted(events)),
                   tuple(sorted((at(w), v) for w, v in watches)))


def team(rows: list[dora.TeamDora], name: str) -> dora.TeamDora:
    return next(r for r in rows if r.team == name)


def test_deployment_frequency_counts_released_events_per_week() -> None:
    rows = compute([h("a", f"1.{i}.0", "pay", scoped=200, released=24 * i + 1) for i in range(4)]
                   + [h("a", "0.9.0", "pay", scoped=2000, released=24 * 40)], NOW)  # 40 days ago
    pay = team(rows, "pay")
    assert pay.released == 4 and pay.window_days == 28
    assert pay.per_week == 1.0  # 4 releases over 4 weeks


def test_lead_time_is_the_median_and_names_what_it_left_out() -> None:
    rows = compute([h("a", "1.0.0", "t", scoped=110, released=100),   # 10 h
                    h("a", "1.1.0", "t", scoped=70, released=50),     # 20 h
                    h("a", "1.2.0", "t", scoped=60, released=30),     # 30 h
                    h("a", "1.3.0", "t", released=10)], NOW)          # no scoped event
    t = team(rows, "t")
    assert t.lead_hours == 20.0 and t.lead_n == 3 and t.lead_left_out == 1


def test_failure_rate_and_the_small_sample_rule() -> None:
    rows = compute([h("a", "1.0.0", "t", scoped=99, released=90),
                    h("a", "1.1.0", "t", scoped=99, released=80, rolled_back=70),
                    h("a", "1.2.0", "t", scoped=99, released=60, watches=((50, "degraded"),)),
                    h("a", "1.3.0", "t", scoped=99, released=40,
                      watches=((30, "healthy"), (20, "degraded")))], NOW)  # first watch healthy
    t = team(rows, "t")
    assert t.released == 4 and t.failed == 2 and t.failure_rate == 0.5
    thin = team(compute([h("b", "1.0.0", "u", scoped=9, released=5),
                         h("b", "1.1.0", "u", scoped=9, released=4, rolled_back=3)], NOW), "u")
    assert thin.failure_rate is None and not thin.enough and thin.released == 2 and thin.failed == 1


def test_restore_time_and_open_failures() -> None:
    rows = compute([
        # fails 50 h ago, the same release is healthy again 45 h ago: 5 h
        h("a", "1.0.0", "t", scoped=99, released=60, watches=((50, "degraded"), (45, "healthy"))),
        # fails 40 h ago; the next release of the same component goes out 30 h ago: 10 h
        h("b", "1.0.0", "t", scoped=99, released=55, rolled_back=40),
        h("b", "1.1.0", "t", scoped=99, released=30),
        # fails 10 h ago and nothing has put it right yet
        h("c", "1.0.0", "t", scoped=99, released=20, watches=((10, "degraded"),)),
    ], NOW)
    t = team(rows, "t")
    assert t.failed == 3
    assert t.restore_n == 2 and t.restore_hours == 7.5 and t.restore_open == 1


def test_every_figure_carries_its_window_count_and_gaps() -> None:
    rows = compute([h("a", "1.0.0", "", scoped=9, released=5),
                    h("z", "0.1.0", "idle", scoped=9000, released=24 * 90)], NOW)
    assert {r.team for r in rows} == {"unowned", "idle"}
    idle = team(rows, "idle")
    assert idle.released == 0 and idle.per_week == 0 and idle.lead_hours is None
    text = "\n".join(render(rows))
    assert "last 28 days" in text and "unowned" in text and "no data" in text
    assert "1 release" in text and "not enough data" in text  # a thin sample shows no percentage
    assert "%" not in text


def test_a_figure_with_enough_releases_shows_its_percentage_and_what_it_left_out() -> None:
    rows = compute([h("a", f"1.{i}.0", "t", scoped=99, released=50 - i,
                      rolled_back=10 if i == 0 else None) for i in range(3)]
                   + [h("a", "2.0.0", "t", released=5)], NOW)
    text = "\n".join(render(rows))
    assert "25%" in text and "1 left out" in text


def test_make_dora_reads_only() -> None:
    source = Path(dora.__file__).read_text(encoding="utf-8")
    assert 'engine("reader")' in source and "REPEATABLE READ" in source
    for word in (".add(", "insert(", "update(", "delete(", ".commit(", "text("):
        assert word not in source, word
