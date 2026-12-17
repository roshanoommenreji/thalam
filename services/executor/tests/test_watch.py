"""`make executor-watch`: live only, every ~15 s, until stopped (SPEC-008-R10)."""
# covers: SPEC-008-R10

from __future__ import annotations

from typing import Any

import pytest
from thalam_executor import __main__ as main
from thalam_executor import run as executor_run
from thalam_shared.env import MissingSetting

LIVE = {"EXECUTOR_MODE": "live", "JIRA_SANDBOX_CLOUD_ID": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        "JIRA_WRITE_EMAIL": "bot@example.com", "JIRA_WRITE_TOKEN": "tok",
        "JIRA_WRITE_PROJECT": "SHOP",
        "SERVICENOW_BASE_URL": "https://" + "example-dev" + ".service-now.com",
        "SERVICENOW_WRITE_USER": "writer", "SERVICENOW_WRITE_PASSWORD": "pw"}


def _settings(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]) -> list[str]:
    asked: list[str] = []

    def read(name: str) -> str:
        asked.append(name)
        if name not in values:
            raise MissingSetting(name)
        return values[name]

    monkeypatch.setattr(main, "setting", read)
    return asked


def _count_passes(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    passes: list[int] = []

    def fake(*args: Any, **kwargs: Any) -> list[str]:
        passes.append(1)
        return []

    monkeypatch.setattr(executor_run, "run_once", fake)
    return passes


def test_watch_in_dry_run_is_refused_before_any_pass_or_credential(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    asked = _settings(monkeypatch, {"EXECUTOR_MODE": "dry-run"})
    passes = _count_passes(monkeypatch)
    assert main.main(["--watch"]) == 2
    assert "watch runs live only" in capsys.readouterr().err
    assert passes == [] and all(not n.startswith(("JIRA_WRITE", "SERVICENOW_WRITE")) for n in asked)


def test_watch_with_no_mode_set_is_dry_run_and_is_refused(
        monkeypatch: pytest.MonkeyPatch) -> None:
    _settings(monkeypatch, {})
    passes = _count_passes(monkeypatch)
    assert main.main(["--watch"]) == 2 and passes == []


def test_watch_runs_a_pass_each_time_until_interrupted_then_exits_0(
        monkeypatch: pytest.MonkeyPatch) -> None:
    _settings(monkeypatch, LIVE)
    passes = _count_passes(monkeypatch)
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr("time.sleep", sleep)
    assert main.main(["--watch"]) == 0
    assert len(passes) == 3 and slept == [15, 15, 15]


def test_a_pass_that_ends_with_an_error_line_does_not_stop_the_watch(
        monkeypatch: pytest.MonkeyPatch) -> None:
    _settings(monkeypatch, LIVE)
    calls: list[int] = []

    def fake(*args: Any, **kwargs: Any) -> list[str]:
        calls.append(1)
        return ["proposal 3: failed at jira.create_version (StepFailed)"] if len(calls) == 1 else []

    monkeypatch.setattr(executor_run, "run_once", fake)
    monkeypatch.setattr("time.sleep",
                        lambda s: (_ for _ in ()).throw(KeyboardInterrupt) if len(calls) == 2
                        else None)
    assert main.main(["--watch"]) == 0 and len(calls) == 2


@pytest.mark.parametrize("raw, expected", [
    (None, 15), ("30", 30), ("5", 5), ("120", 120),
    ("4", 15), ("121", 15), ("0", 15), ("-1", 15), ("abc", 15), ("", 15), ("1.5", 15),
])
def test_the_watch_pause_is_read_from_the_setting_with_a_safe_default(
        monkeypatch: pytest.MonkeyPatch, raw: str | None, expected: int) -> None:
    _settings(monkeypatch, {} if raw is None else {"EXECUTOR_WATCH_SECONDS": raw})
    assert main.watch_seconds() == expected


def test_loop_keeps_its_ten_second_pause_in_any_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    _settings(monkeypatch, {})
    _count_passes(monkeypatch)
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        raise KeyboardInterrupt

    monkeypatch.setattr("time.sleep", sleep)
    assert main.main(["--loop"]) == 0 and slept == [10]
