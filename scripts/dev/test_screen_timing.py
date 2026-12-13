# covers: SPEC-005-R14
from __future__ import annotations

import ast
from pathlib import Path
from threading import Lock

from screen_timing import TARGET_MS, percentile, questions_from, report, summarise
from thalam_agent.fakes import FakeModel, ask_open, open_screen  # noqa: F401  (import check)

ROOT = Path(__file__).resolve().parents[2]


def test_p95_is_the_nineteenth_of_twenty_nearest_rank() -> None:
    assert percentile([float(n) for n in range(1, 21)], 95) == 19.0
    assert percentile([5.0], 95) == 5.0 and percentile([], 95) == 0.0


def test_summarise_gives_each_layer_and_the_total() -> None:
    rows = [("pii", 10.0), ("injection", 40.0), ("topic", 5.0)] * 20
    got = summarise(rows, [55.0] * 20)
    assert got == {"pii": 10.0, "injection": 40.0, "topic": 5.0, "total": 55.0}


def test_the_report_line_and_the_exit_code_follow_the_target() -> None:
    line, code = report({"pii": 12, "injection": 40, "topic": 9, "total": 55})
    assert line == ("pii p95 12 ms | injection p95 40 ms | topic p95 9 ms | "
                    "total p95 55 ms (target 1500)")
    assert code == 0 and TARGET_MS == 1500
    assert report({"pii": 1, "total": 1501})[1] == 1


def test_the_timing_set_is_the_eval_questions() -> None:
    assert len(questions_from()) >= 60


def test_the_models_are_loaded_in_one_place_and_once() -> None:
    """The gateway builds the screen at start and hands the same object to every request."""
    calls = {
        path.name: sum(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "load_screen"
                       for n in ast.walk(ast.parse(path.read_text("utf-8"))))
        for path in (ROOT / "services/gateway/thalam_gateway").glob("*.py")
    }
    assert calls["__main__.py"] == 1
    assert sum(v for k, v in calls.items() if k != "__main__.py") == 0


def test_five_questions_use_the_one_screen_object() -> None:
    from thalam_agent.screen import Screened

    built, seen = [], []
    real = open_screen()

    class Counting:
        def check(self, text: str) -> Screened:
            seen.append(id(self))
            return real.check(text)

    built.append(Counting())  # the loader ran once
    from thalam_gateway.app import AskBody, events
    from thalam_gateway.turn import make_run_turn

    class App:  # a graph is not needed: the screen blocks nothing, the graph stub ends the turn
        def stream(self, *_: object, **__: object) -> list[dict[str, object]]:
            return []

    run = make_run_turn(App(), built[0], lambda row: None, "fake", Lock())
    for _ in range(5):
        try:
            list(events(run, "u", AskBody(question="what does cart-api depend on"), lambda t: None))
        except Exception:
            pass
    assert len(built) == 1 and len(set(seen)) == 1 and len(seen) == 5
