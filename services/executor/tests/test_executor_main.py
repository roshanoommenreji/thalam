"""The executor's command line: modes, credentials only in live mode, exit codes (SPEC-007-R8)."""
# covers: SPEC-007-R8

from __future__ import annotations

import pytest
from thalam_executor import __main__ as main
from thalam_executor import run as executor_run
from thalam_shared.env import MissingSetting
from thalam_shared.proposals import STEP_CLOSE, STEP_JIRA, STEP_PUBLISH, STEP_RELEASE, STEP_SNOW

GOOD = {"JIRA_SANDBOX_CLOUD_ID": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        "JIRA_WRITE_EMAIL": "bot@example.com", "JIRA_WRITE_TOKEN": "tok",
        "JIRA_WRITE_PROJECT": "SHOP",
        "SERVICENOW_BASE_URL": "https://" + "example-dev" + ".service-now.com",
        "SERVICENOW_WRITE_USER": "writer", "SERVICENOW_WRITE_PASSWORD": "pw"}


def _settings(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]) -> None:
    def read(name: str) -> str:
        if name not in values:
            raise MissingSetting(name)
        return values[name]

    monkeypatch.setattr(main, "setting", read)


def test_both_writers_are_built_from_the_write_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    _settings(monkeypatch, GOOD)
    assert set(main.writers_from()) == {STEP_JIRA, STEP_SNOW, STEP_RELEASE, STEP_CLOSE,
                                        STEP_PUBLISH}


@pytest.mark.parametrize("name", sorted(GOOD))
@pytest.mark.parametrize("bad", ["missing", "placeholder", "", "<your-value>"])
def test_a_missing_or_placeholder_credential_stops_live_mode_naming_it(
        monkeypatch: pytest.MonkeyPatch, name: str, bad: str) -> None:
    values = {k: v for k, v in GOOD.items() if k != name}
    if bad != "missing":
        values[name] = bad
    _settings(monkeypatch, values)
    with pytest.raises(MissingSetting) as raised:
        main.writers_from()
    assert raised.value.args[0] == name


def test_dry_run_never_reads_a_write_credential(monkeypatch: pytest.MonkeyPatch,
                                                capsys: pytest.CaptureFixture[str]) -> None:
    asked: list[str] = []

    def read(name: str) -> str:
        asked.append(name)
        raise MissingSetting(name)

    monkeypatch.setattr(main, "setting", read)
    monkeypatch.setattr(executor_run, "run_once", lambda *a, **k: [])
    assert main.main([]) == 0
    assert all(not n.startswith(("JIRA_WRITE", "SERVICENOW_WRITE")) for n in asked)
    assert "dry-run mode (nothing is sent anywhere)" in capsys.readouterr().out


def test_live_mode_without_credentials_exits_2_and_names_the_setting(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _settings(monkeypatch, {"EXECUTOR_MODE": "live"})
    assert main.main([]) == 2
    assert "set JIRA_SANDBOX_CLOUD_ID in .env" in capsys.readouterr().err


def test_a_bad_mode_exits_2(monkeypatch: pytest.MonkeyPatch,
                            capsys: pytest.CaptureFixture[str]) -> None:
    _settings(monkeypatch, {"EXECUTOR_MODE": "LIVE"})
    assert main.main([]) == 2
    assert "EXECUTOR_MODE must be dry-run or live" in capsys.readouterr().err
