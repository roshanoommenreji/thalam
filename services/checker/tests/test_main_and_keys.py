"""`make check` exits by verdict, and the checker names no write key (SPEC-009-R8)."""
# covers: SPEC-009-R8

from __future__ import annotations

from pathlib import Path

import pytest
from thalam_checker import __main__ as cli
from thalam_checker import run
from thalam_checker.model import Result

PACKAGE = Path(__file__).parents[1] / "thalam_checker"
RESULT = Result("ci_green", "blocking", "pass", "ok", "run-1")


def _fake(verdict: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "run_gate", lambda *a, **k: run.RunResult(7, verdict, (RESULT,),
                                                                       "seeded"))


def test_a_go_exits_zero_and_prints_the_report(monkeypatch: pytest.MonkeyPatch,
                                               capsys: pytest.CaptureFixture[str]) -> None:
    _fake("go", monkeypatch)
    assert cli.main(["payments-gw", "3.3.0"]) == 0
    out = capsys.readouterr().out
    assert "readiness of payments-gw 3.3.0: go (run 7)" in out and "evidence: seeded" in out


def test_a_no_go_exits_one(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake("no-go", monkeypatch)
    assert cli.main(["payments-gw", "3.3.0"]) == 1


@pytest.mark.parametrize("argv", [["Payments GW", "3.3.0"], ["payments-gw", "3.3"],
                                  ["payments-gw", "3.3.0; drop table proposal"]])
def test_bad_input_exits_two_before_anything_is_read(argv: list[str]) -> None:
    assert cli.main(argv) == 2


def test_an_unknown_release_exits_two(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> None:
        raise run.UnknownRelease("no release")

    monkeypatch.setattr(run, "run_gate", boom)
    assert cli.main(["payments-gw", "9.9.9"]) == 2


def test_the_checker_names_no_write_key_no_model_and_no_slack() -> None:
    """The gate reads. It holds no Jira or ServiceNow write setting, no model, no Slack token."""
    banned = ("JIRA_WRITE", "SERVICENOW_WRITE", "SLACK_", "LLM_", "ANTHROPIC", "FOUNDRY",
              "thalam_executor", "thalam_approver", "thalam_executor", "engine(\"agent\")",
              "engine(\"executor\")", "engine(\"approver\")", "engine(\"owner\")")
    for path in PACKAGE.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for word in banned:
            assert word not in source, (path.name, word)
