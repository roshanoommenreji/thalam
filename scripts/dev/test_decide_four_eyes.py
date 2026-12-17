"""`make decide` passes the OS login and the four-eyes setting to the shared rule (SPEC-008-R4).

The rule itself is proved against the real roles in services/shared/tests/test_four_eyes.py; this
file proves the command line is wired to it, with fakes, so it never touches a database.
"""
# covers: SPEC-008-R4

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import decide
import pytest


class _Engine:
    @contextmanager
    def begin(self) -> Iterator[object]:
        yield object()


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    record: dict[str, Any] = {}

    def fake_decide(connection: object, number: int, verdict: str, reason: str, user: str,
                    minutes: int, *, four_eyes: bool = True) -> tuple[bool, str]:
        record.update(number=number, verdict=verdict, user=user, four_eyes=four_eyes)
        return True, f"proposal {number} approved"

    monkeypatch.setattr(decide, "decide", fake_decide)
    monkeypatch.setattr(decide, "engine", lambda role: _Engine())
    monkeypatch.setattr(decide, "expiry_minutes", lambda: 240)
    monkeypatch.setattr("getpass.getuser", lambda: "alice")
    return record


def _env(monkeypatch: pytest.MonkeyPatch, four_eyes: str, where: str) -> None:
    values = {"APPROVAL_FOUR_EYES": four_eyes, "THALAM_ENV": where}
    monkeypatch.setattr(decide, "_optional", lambda name: values.get(name, ""))


def test_four_eyes_is_on_when_nothing_is_set(seen: dict[str, Any],
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, "", "")
    assert decide.main(["decide", "7", "approve"]) == 0
    assert seen == {"number": 7, "verdict": "approve", "user": "alice", "four_eyes": True}


def test_off_is_honoured_locally(seen: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
                                 capsys: pytest.CaptureFixture[str]) -> None:
    _env(monkeypatch, "off", "local")
    assert decide.main(["decide", "7", "approve"]) == 0
    assert seen["four_eyes"] is False
    assert "four-eyes is off" in capsys.readouterr().err


def test_off_is_ignored_in_any_other_environment(seen: dict[str, Any],
                                                 monkeypatch: pytest.MonkeyPatch,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    _env(monkeypatch, "off", "staging")
    assert decide.main(["decide", "7", "approve"]) == 0
    assert seen["four_eyes"] is True
    assert "ignored" in capsys.readouterr().err
