"""`make notes` exits by what happened, and the noter names no write key (SPEC-010-R9, R11)."""
# covers: SPEC-010-R9, SPEC-010-R11

from __future__ import annotations

from pathlib import Path

import pytest
from noter_cases import facts
from thalam_noter import __main__ as cli
from thalam_noter import run
from thalam_noter.model import Draft, Line

PACKAGE = Path(__file__).parents[1] / "thalam_noter"
SET = facts(("jira:FIN-411", "Fix rounding"))
LINE = Line("Rounding fixed.", ("jira:FIN-411",), False)


def _fake(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "run_notes", lambda *a, **k: run.Result(
        5, SET, Draft((LINE,), "model", ()), {"engineering": [LINE], "customer": [LINE],
                                              "cab": [LINE]}))
    monkeypatch.setattr(cli, "OllamaModel", lambda *a, **k: object())
    monkeypatch.setattr(cli, "setting", lambda name: "x")
    monkeypatch.setattr(cli, "jira_from", lambda: None)


def test_a_stored_draft_exits_zero_and_prints_the_three_audiences(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _fake(monkeypatch)
    assert cli.main(["payments-gw", "3.2.1"]) == 0
    out = capsys.readouterr().out
    assert "release notes for payments-gw 3.2.1: draft 5" in out
    assert "Engineering changelog:" in out and "Rounding fixed." in out


@pytest.mark.parametrize("argv", [["Payments GW", "3.3.0"], ["payments-gw", "3.3"],
                                  ["payments-gw", "3.3.0; drop table proposal"]])
def test_bad_input_exits_two_before_anything_is_read(argv: list[str]) -> None:
    assert cli.main(argv) == 2


def test_an_unknown_release_exits_two(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake(monkeypatch)

    def refuse(*a: object, **k: object) -> run.Result:
        raise run.UnknownRelease("payments-gw 9.9.9")

    monkeypatch.setattr(run, "run_notes", refuse)
    assert cli.main(["payments-gw", "9.9.9"]) == 2


def test_the_noter_names_no_jira_or_servicenow_write_setting() -> None:
    for path in PACKAGE.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for banned in ("JIRA_WRITE", "SERVICENOW_WRITE", "SLACK_BOT", "ANTHROPIC_FOUNDRY",
                       "LLM_HOSTED"):
            assert banned not in source, (path.name, banned)
