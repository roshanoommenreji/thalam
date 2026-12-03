"""python -m thalam_collector load: its exit codes and what it prints. No database."""
# covers: SPEC-002-R6

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, NoReturn

import psycopg
import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import OperationalError, ProgrammingError
from thalam_collector import __main__ as cli
from thalam_collector.load import Report
from thalam_collector.problems import LoadError, Problem
from thalam_shared.env import MissingSetting

Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> Run:
    def go(*argv: str) -> tuple[int, str, str]:
        code = cli.main(["load", *(argv or (str(tmp_path),))])
        captured = capsys.readouterr()
        return code, captured.out, captured.err
    return go


@pytest.fixture
def memory(monkeypatch: pytest.MonkeyPatch) -> Engine:
    """A stand-in engine, so a Session opens and closes without Postgres."""
    stand_in = create_engine("sqlite://")
    monkeypatch.setattr(cli, "engine", lambda role: stand_in)
    return stand_in


def _read_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "read_company", lambda folder: object())


def _load_returns(monkeypatch: pytest.MonkeyPatch, report: Report) -> None:
    monkeypatch.setattr(cli, "load", lambda session, company, *, now: report)


def _load_raises(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    def load(session: Any, company: Any, *, now: Any) -> NoReturn:
        raise error
    monkeypatch.setattr(cli, "load", load)


def _problems(monkeypatch: pytest.MonkeyPatch, problems: list[Problem]) -> None:
    def read(folder: Path) -> NoReturn:
        raise LoadError(problems)
    monkeypatch.setattr(cli, "read_company", read)


def test_problems_exit_1_and_nothing_is_written(monkeypatch: pytest.MonkeyPatch, run: Run) -> None:
    _problems(monkeypatch, [Problem("catalog/a.yaml", "documents[0]", "bad one"),
                            Problem("releases/b.yaml", "releases[1]", "bad two")])
    code, out, err = run()
    assert code == cli.EXIT_PROBLEMS == 1
    assert out == ""
    assert err.splitlines() == [
        "problem: catalog/a.yaml: documents[0]: bad one",
        "problem: releases/b.yaml: releases[1]: bad two",
        "nothing was written"]


def test_a_file_name_cannot_steer_the_terminal(monkeypatch: pytest.MonkeyPatch, run: Run) -> None:
    _problems(monkeypatch, [Problem("catalog/a\u202eb\x1b[31mc.yml", "(file)", "only .yaml")])
    code, out, err = run()
    assert code == 1
    assert "\u202e" not in err and "\x1b" not in err
    assert "problem: catalog/a b [31mc.yml: (file): only .yaml" in err


def test_a_long_file_name_is_cut(monkeypatch: pytest.MonkeyPatch, run: Run) -> None:
    _problems(monkeypatch, [Problem("catalog/" + "x" * 5000 + ".yml", "(file)", "only .yaml")])
    _, _, err = run()
    assert len(err.splitlines()[0]) < 300


def test_at_most_50_problems_print(monkeypatch: pytest.MonkeyPatch, run: Run) -> None:
    _problems(monkeypatch, [Problem("releases/c.yaml", f"releases[{n}]", "bad")
                            for n in range(120)])
    code, _, err = run()
    lines = err.splitlines()
    assert code == 1
    assert sum(line.startswith("problem: ") for line in lines) == 50
    assert lines[-2:] == ["and 70 more", "nothing was written"]


def test_exactly_50_problems_print_without_a_tail(monkeypatch: pytest.MonkeyPatch,
                                                  run: Run) -> None:
    _problems(monkeypatch, [Problem("releases/c.yaml", f"releases[{n}]", "bad")
                            for n in range(50)])
    _, _, err = run()
    assert "more" not in err


def test_a_missing_folder_is_one_line_and_exit_2(monkeypatch: pytest.MonkeyPatch, run: Run,
                                                 tmp_path: Path) -> None:
    def never(folder: Path) -> NoReturn:
        raise AssertionError("a folder that is not there must not be read")
    monkeypatch.setattr(cli, "read_company", never)
    code, out, err = run(str(tmp_path / "nope"))
    assert (code, out) == (cli.EXIT_USAGE, "")
    assert err.startswith("no such folder: ") and len(err.splitlines()) == 1


def test_a_file_is_not_a_folder(monkeypatch: pytest.MonkeyPatch, run: Run,
                                tmp_path: Path) -> None:
    (tmp_path / "plain.txt").write_text("x", encoding="utf-8")
    _read_returns(monkeypatch)
    code, _, err = run(str(tmp_path / "plain.txt"))
    assert code == 2 and err.startswith("no such folder: ")


def test_the_folder_name_is_printed_safely(run: Run) -> None:
    code, _, err = run("no\u202e\x1bwhere")
    assert code == 2
    assert "\u202e" not in err and "\x1b" not in err


def test_a_missing_setting_exits_2(monkeypatch: pytest.MonkeyPatch, run: Run) -> None:
    _read_returns(monkeypatch)

    def engine(role: str) -> NoReturn:
        raise MissingSetting("THALAM_LOADER_PASSWORD")
    monkeypatch.setattr(cli, "engine", engine)
    code, _, err = run()
    assert code == cli.EXIT_USAGE
    assert err.strip() == "set THALAM_LOADER_PASSWORD in .env (see .env.example)"


def test_the_exit_codes_are_the_ones_contract_k7_freezes() -> None:
    # K7 rule 3: 0 loaded, 1 a problem or Postgres unreachable, 2 a missing setting. `make ask`
    # also exits 1 when Postgres is unreachable, and keeps 3 for "answered, with blockers".
    assert (cli.EXIT_LOADED, cli.EXIT_PROBLEMS, cli.EXIT_USAGE, cli.EXIT_DATABASE) == (0, 1, 2, 1)


def test_an_unreachable_database_exits_1_with_the_hint(monkeypatch: pytest.MonkeyPatch,
                                                       run: Run) -> None:
    _read_returns(monkeypatch)

    def engine(role: str) -> NoReturn:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))
    monkeypatch.setattr(cli, "engine", engine)
    code, out, err = run()
    assert (code, out) == (cli.EXIT_DATABASE, "")
    assert "Postgres is not reachable as thalam_loader" in err
    assert "make db-up" in err and "make migrate" in err and "make db-roles" in err
    assert "connection refused" not in err and "SELECT 1" not in err


def test_a_refused_login_is_unreachable_too(monkeypatch: pytest.MonkeyPatch, run: Run,
                                            memory: Engine) -> None:
    _read_returns(monkeypatch)
    _load_raises(monkeypatch, OperationalError(
        "SELECT 1", {}, psycopg.errors.InvalidPassword("password authentication failed")))
    code, _, err = run()
    assert code == 1 and "Postgres is not reachable as thalam_loader" in err


def test_insufficient_privilege_points_at_db_roles(monkeypatch: pytest.MonkeyPatch, run: Run,
                                                   memory: Engine) -> None:
    _read_returns(monkeypatch)
    _load_raises(monkeypatch, ProgrammingError(
        "UPDATE release SET version = 'x'", {"v": "secret-value"},
        psycopg.errors.InsufficientPrivilege("permission denied for table release")))
    code, out, err = run()
    assert (code, out) == (cli.EXIT_DATABASE, "")
    assert "load failed: InsufficientPrivilege, SQLSTATE 42501" in err
    assert "make db-roles" in err
    assert "UPDATE" not in err and "secret-value" not in err and "permission denied" not in err


def test_a_unique_violation_gives_its_class_and_state_only(monkeypatch: pytest.MonkeyPatch,
                                                           run: Run, memory: Engine) -> None:
    _read_returns(monkeypatch)
    _load_raises(monkeypatch, ProgrammingError(
        "INSERT INTO component", {}, psycopg.errors.UniqueViolation("duplicate key (api)")))
    code, _, err = run()
    assert code == 1
    assert err.strip() == "load failed: UniqueViolation, SQLSTATE 23505"


def test_a_deadlock_is_not_called_unreachable(monkeypatch: pytest.MonkeyPatch, run: Run,
                                              memory: Engine) -> None:
    _read_returns(monkeypatch)
    _load_raises(monkeypatch, OperationalError(
        "SELECT 1", {}, psycopg.errors.DeadlockDetected("deadlock detected")))
    code, _, err = run()
    assert code == 1
    assert err.strip() == "load failed: DeadlockDetected, SQLSTATE 40P01"


def test_a_load_prints_its_warnings_then_what_it_added(monkeypatch: pytest.MonkeyPatch, run: Run,
                                                       memory: Engine) -> None:
    _read_returns(monkeypatch)
    _load_returns(monkeypatch, Report({"component": 2, "release": 3}, (), ("one", "two")))
    code, out, err = run()
    assert (code, err) == (cli.EXIT_LOADED, "")
    assert out.splitlines() == ["warning: one", "warning: two", "loaded: 2 component, 3 release"]


def test_an_identical_load_prints_nothing_new(monkeypatch: pytest.MonkeyPatch, run: Run,
                                              memory: Engine) -> None:
    _read_returns(monkeypatch)
    _load_returns(monkeypatch, Report({}, (), ()))
    code, out, _ = run()
    assert (code, out) == (0, "loaded: nothing new\n")


def test_changes_other_than_additions_are_printed_after_them(monkeypatch: pytest.MonkeyPatch,
                                                             run: Run, memory: Engine) -> None:
    _read_returns(monkeypatch)
    _load_returns(monkeypatch, Report(
        {"component": 1}, ("gone",), (), updated={"component": 1, "release_item": 2},
        removed={"dependency": 1}, revived=("old-svc",)))
    _, out, _ = run()
    assert out == ("loaded: 1 component; retired: gone; updated: component 1, release_item 2;"
                   " removed: dependency 1; revived: old-svc\n")


def test_a_warning_still_prints_before_nothing_new(monkeypatch: pytest.MonkeyPatch, run: Run,
                                                   memory: Engine) -> None:
    _read_returns(monkeypatch)
    _load_returns(monkeypatch, Report({}, (), ("kept",)))
    code, out, _ = run()
    assert (code, out) == (0, "warning: kept\nloaded: nothing new\n")
