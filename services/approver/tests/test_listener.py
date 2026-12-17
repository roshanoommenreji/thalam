"""The socket listener acknowledges first and passes on only three strings (SPEC-008-R3, R8)."""
# covers: SPEC-008-R3, SPEC-008-R8

from __future__ import annotations

from typing import Any

from slack_sdk.socket_mode.request import SocketModeRequest
from slack_sdk.socket_mode.response import SocketModeResponse
from thalam_approver.listener import make_listener


class _Client:
    def __init__(self, log: list[str]) -> None:
        self.log = log

    def send_socket_mode_response(self, response: SocketModeResponse) -> None:
        self.log.append(f"ack:{response.envelope_id}")


class _Clicker:
    def __init__(self, log: list[str]) -> None:
        self.log = log

    def handle(self, slack_id: str, action: str, value: str) -> None:
        self.log.append(f"click:{slack_id}:{action}:{value}")


def run(kind: str, payload: Any) -> list[str]:
    log: list[str] = []
    listen = make_listener(_Clicker(log))  # type: ignore[arg-type]
    listen(_Client(log), SocketModeRequest(type=kind, envelope_id="E1", payload=payload))
    return log


def test_a_button_click_is_acknowledged_first_then_handled() -> None:
    log = run("interactive", {"type": "block_actions", "user": {"id": "U1ABC", "name": "x"},
                              "actions": [{"action_id": "thalam_approve", "value": "7",
                                           "block_id": "ignored"}],
                              "channel": {"id": "CATTACKER"}, "message": {"ts": "1.1"}})
    assert log == ["ack:E1", "click:U1ABC:thalam_approve:7"]


def test_other_messages_are_acknowledged_and_dropped() -> None:
    assert run("events_api", {"event": {"type": "message"}}) == ["ack:E1"]
    assert run("slash_commands", {"command": "/x"}) == ["ack:E1"]
    assert run("interactive", {"type": "view_submission"}) == ["ack:E1"]


def test_a_malformed_payload_is_dropped_not_raised() -> None:
    for payload in ({}, {"type": "block_actions"},
                    {"type": "block_actions", "user": "U1", "actions": "x"},
                    {"type": "block_actions", "user": {"id": 5}, "actions": [None, 3]}):
        log = run("interactive", payload)
        assert log[0] == "ack:E1" and not any(item.startswith("click:U1") for item in log[1:])


def test_non_string_fields_become_empty_strings() -> None:
    log = run("interactive", {"type": "block_actions", "user": {"id": "U1ABC"},
                              "actions": [{"action_id": 3, "value": None}]})
    assert log == ["ack:E1", "click:U1ABC::"]
