"""make ask (SPEC-002-R12): the answers, the exit codes, and validated fields only."""
# covers: SPEC-002-R12

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from thalam_shared import ask, db
from thalam_shared.ask import ANSWERED, BAD_INPUT, BLOCKED, UNREACHABLE, USAGE, answer, main
from thalam_shared.env import MissingSetting
from thalam_shared.graph import Component, Graph, Need, Release, Window, make_graph
from thalam_shared.lifecycle import current

PLANTED = "\x1b[31mplanted"


def rel(component: str, version: str, state: str = "planned",
        needs: Iterable[tuple[str, str]] = (), day: date = date(2026, 12, 1)) -> Release:
    return Release(component, version, state, (day, day), tuple(Need(c, s) for c, s in needs))


# An owner and a window name a Graph can hold but ask never prints: planted terminal escapes.
GATE = make_graph(
    [Component(n, PLANTED) for n in ("cart-api", "catalog-svc", "ledger-svc", "pricing-svc",
                                     "web-shop")],
    [("cart-api", "pricing-svc"), ("cart-api", "catalog-svc"), ("pricing-svc", "ledger-svc"),
     ("web-shop", "catalog-svc")],
    [
        rel("catalog-svc", "2.5.0", "released"),
        rel("ledger-svc", "4.2.0", "released"),
        rel("pricing-svc", "1.7.0", "released"),
        rel("pricing-svc", "1.8.0", "scoped", [("ledger-svc", ">=4.1.0")], date(2026, 12, 3)),
        rel("cart-api", "2.3.0", needs=[("pricing-svc", ">=1.8.0"), ("catalog-svc", ">=2.5.0")],
            day=date(2026, 12, 8)),
        rel("web-shop", "5.1.0", needs=[("catalog-svc", ">=3.0.0")], day=date(2026, 12, 11)),
    ],
    [Window(PLANTED, "freeze", date(2026, 12, 19), date(2027, 1, 4))],
)

LOOP = make_graph([Component("a", "t"), Component("b", "t")], [], [
    rel("a", "1.0.0", needs=[("b", ">=1.0.0")]), rel("b", "1.0.0", needs=[("a", ">=1.0.0")])])


def test_before_prints_the_answer_upstream_first() -> None:
    assert answer(GATE, ["before", "cart-api", "2.3"]) == (ANSWERED, [
        "cart-api 2.3.0 · planned · window 2026-12-08",
        "Ship first, in order:",
        "  1. pricing-svc 1.8.0 · scoped · 2026-12-03 · cart-api 2.3.0 needs >=1.8.0, "
        "prod runs 1.7.0",
        "Already satisfied:",
        "  - catalog-svc >=2.5.0 (for cart-api 2.3.0) · prod runs 2.5.0",
        "  - ledger-svc >=4.1.0 (for pricing-svc 1.8.0) · prod runs 4.2.0",
        "Blockers: none",
    ])


def test_an_answer_with_blockers_exits_3() -> None:
    assert answer(GATE, ["before", "web-shop", "5.1.0"]) == (BLOCKED, [
        "web-shop 5.1.0 · planned · window 2026-12-11",
        "Ship first: nothing",
        "Blockers:",
        "  - web-shop 5.1.0 needs catalog-svc >=3.0.0: "
        "no release satisfies >=3.0.0 (prod runs 2.5.0)",
    ])


def test_a_release_already_in_prod_needs_nothing_before_it() -> None:
    assert answer(GATE, ["before", "pricing-svc", "1.7.0"]) == (ANSWERED, [
        "pricing-svc 1.7.0 · released · window 2026-12-01",
        "Ship first: nothing",
        "Blockers: none",
    ])


def test_upstream_downstream_and_order() -> None:
    assert answer(GATE, ["upstream", "cart-api"]) == (ANSWERED, [
        "upstream of cart-api:", "  - catalog-svc", "  - ledger-svc", "  - pricing-svc"])
    assert answer(GATE, ["downstream", "ledger-svc"]) == (ANSWERED, [
        "downstream of ledger-svc:", "  - cart-api", "  - pricing-svc"])
    assert answer(GATE, ["order"]) == (ANSWERED, [
        "In flight, in a safe order:", "  1. pricing-svc 1.8.0 · scoped · 2026-12-03",
        "  2. web-shop 5.1.0 · planned · 2026-12-11", "  3. cart-api 2.3.0 · planned · 2026-12-08"])


def test_a_component_with_nothing_upstream_or_downstream_says_none() -> None:
    assert answer(GATE, ["upstream", "ledger-svc"]) == (ANSWERED, [
        "upstream of ledger-svc:", "  none"])
    assert answer(GATE, ["downstream", "cart-api"]) == (ANSWERED, [
        "downstream of cart-api:", "  none"])


def test_an_empty_graph_has_nothing_in_flight() -> None:
    assert answer(make_graph([], [], []), ["order"]) == (ANSWERED, [
        "In flight, in a safe order:", "  none"])


@pytest.mark.parametrize(("words", "line"), [
    (["before", "nope", "1.0"], "no component named 'nope'"),
    (["upstream", "nope"], "no component named 'nope'"),
    (["downstream", "nope"], "no component named 'nope'"),
    (["before", "cart-api", "9.9"], "no release cart-api 9.9.0"),
    (["before", "cart-api", "two"], "not a version: 'two' (expected X.Y.Z)"),
    (["sideways"], USAGE),
    (["before", "cart-api"], USAGE),
    (["before", "cart-api", "2.3", "now"], USAGE),
    (["upstream"], USAGE),
    (["order", "cart-api"], USAGE),
    ([], USAGE),
])
def test_bad_input_exits_2(words: list[str], line: str) -> None:
    assert answer(GATE, words) == (BAD_INPUT, [line])


def test_a_loop_exits_3_and_names_it() -> None:
    code, lines = answer(LOOP, ["before", "a", "1.0.0"])
    assert code == BLOCKED and lines[0].startswith("the needs form a loop")
    code, lines = answer(LOOP, ["order"])
    assert code == BLOCKED and lines[0].startswith("the needs form a loop")


def test_no_free_text_reaches_the_output() -> None:
    questions = (["before", "cart-api", "2.3"], ["before", "web-shop", "5.1.0"],
                 ["upstream", "web-shop"], ["downstream", "ledger-svc"], ["order"],
                 ["before", "\x1b[2Jcart", "1.0"], ["before", "cart-api", "\x1b[2J"],
                 ["upstream", "\x1b[2Jcart"], ["sideways\x1b[2J"])
    for words in questions:
        lines = answer(GATE, words)[1]
        assert lines, words
        # The planted owner and window name are in the graph; a terminal escape (or any control
        # character) in what typed input echoes comes back through repr(), as text.
        assert all(line.isprintable() for line in lines), words
        assert not any(PLANTED in line or "\x1b" in line for line in lines), words


# ---- main: the exit code, the stream and the words the user reads ------------------------------


def _reads(monkeypatch: pytest.MonkeyPatch, graph: Graph) -> None:
    monkeypatch.setattr(ask, "read_graph", lambda: graph)


def test_main_prints_an_answer_on_stdout(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _reads(monkeypatch, GATE)
    assert main(["before", "cart-api", "2.3"]) == ANSWERED
    out, err = capsys.readouterr()
    assert out.splitlines() == answer(GATE, ["before", "cart-api", "2.3"])[1]
    assert err == ""


def test_main_prints_blockers_and_loops_on_stdout_with_exit_3(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _reads(monkeypatch, GATE)
    assert main(["before", "web-shop", "5.1.0"]) == BLOCKED
    out, err = capsys.readouterr()
    assert "Blockers:" in out and err == ""
    _reads(monkeypatch, LOOP)
    assert main(["order"]) == BLOCKED
    out, err = capsys.readouterr()
    assert out.startswith("the needs form a loop") and err == ""


def test_main_prints_a_bad_question_on_stderr_with_exit_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _reads(monkeypatch, GATE)
    assert main(["before", "nope", "1.0"]) == BAD_INPUT
    out, err = capsys.readouterr()
    assert out == "" and err == "no component named 'nope'\n"


def test_bad_input_never_opens_the_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never() -> Graph:
        raise AssertionError("the database was opened for a question that cannot be answered")

    monkeypatch.setattr(ask, "read_graph", never)
    assert main(["sideways"]) == BAD_INPUT
    assert USAGE in capsys.readouterr().err


def test_an_unreachable_database_exits_1_without_its_address(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name, value in {"POSTGRES_HOST": "127.0.0.1", "POSTGRES_PORT": "9", "POSTGRES_DB": "x",
                        "THALAM_READER_PASSWORD": "pw-must-not-print"}.items():
        monkeypatch.setenv(name, value)
    db.engine.cache_clear()
    try:
        assert main(["order"]) == UNREACHABLE
    finally:
        db.engine.cache_clear()
    out, err = capsys.readouterr()
    assert out == ""
    assert "make db-up" in err
    assert "pw-must-not-print" not in err and "127.0.0.1" not in err
    assert "Traceback" not in err and "postgresql" not in err


def test_a_missing_setting_exits_2_and_names_only_the_setting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing() -> Graph:
        raise MissingSetting("THALAM_READER_PASSWORD")

    monkeypatch.setattr(ask, "read_graph", missing)
    assert main(["order"]) == BAD_INPUT
    out, err = capsys.readouterr()
    assert out == "" and err == "set THALAM_READER_PASSWORD in .env (see .env.example)\n"


def test_a_release_with_no_events_is_one_plain_line_not_a_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The loader never writes one, but a hand-edited database could hold it: lifecycle.current
    raises, and the user reads a line, not a stack trace."""

    def no_events() -> Graph:
        current([])
        raise AssertionError("current([]) must raise")

    monkeypatch.setattr(ask, "read_graph", no_events)
    assert main(["order"]) == UNREACHABLE
    out, err = capsys.readouterr()
    assert out == "" and len(err.splitlines()) == 1
    assert "make load" in err and "Traceback" not in err


def test_a_snapshot_the_graph_refuses_never_echoes_what_the_database_held(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """make_graph's message quotes the bad value ("not a version range: 'banana'"): free text
    from the database, which ask must not print."""

    def refused() -> Graph:
        return make_graph([Component("a", "t"), Component("b", "t")], [], [
            rel("a", "1.0.0", needs=[("b", "\x1b[2Jbanana")])])

    monkeypatch.setattr(ask, "read_graph", refused)
    assert main(["order"]) == UNREACHABLE
    out, err = capsys.readouterr()
    assert out == "" and len(err.splitlines()) == 1
    assert "banana" not in err and "\x1b" not in err and "Traceback" not in err


def test_the_real_reader_login_reads_in_one_repeatable_read_snapshot(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """read_graph opens thalam_reader at REPEATABLE READ, as K2 and R12 say; load_graph leaves
    the transaction to its caller. Not the `db` fixture: its TRUNCATE locks would block a second
    connection."""
    seen: dict[str, object] = {}

    def look(session: Session) -> Graph:
        seen["user"] = session.execute(text("SELECT current_user")).scalar()
        seen["isolation"] = session.execute(text("SHOW transaction_isolation")).scalar()
        return make_graph([], [], [])

    monkeypatch.setattr(ask, "load_graph", look)
    try:
        assert ask.read_graph() == make_graph([], [], [])
    except MissingSetting as exc:
        pytest.fail(f"set {exc.args[0]} in .env (see .env.example)")
    except OperationalError:
        pytest.fail("cannot log in as thalam_reader: run `make db-roles` (passwords in .env)")
    assert seen == {"user": "thalam_reader", "isolation": "repeatable read"}
