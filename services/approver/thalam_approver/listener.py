"""Turns a Socket Mode message into a call on the Clicker (SPEC-008-R3, R8).

Slack must be told within three seconds that a message arrived, so the acknowledgement goes first
and the work after. Only button clicks (`block_actions`) are looked at; every other message is
acknowledged and dropped. What is passed on is exactly three strings: the Slack user ID, the
button's action id, and its value. A malformed payload is dropped, never raised: a listener that
throws kills the socket.
"""

from __future__ import annotations

from typing import Any, Protocol

from slack_sdk.socket_mode.request import SocketModeRequest
from slack_sdk.socket_mode.response import SocketModeResponse

from thalam_approver.clicks import Clicker


class Acknowledger(Protocol):
    def send_socket_mode_response(self, response: SocketModeResponse) -> None: ...


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def make_listener(clicker: Clicker) -> Any:
    def listen(client: Acknowledger, request: SocketModeRequest) -> None:
        client.send_socket_mode_response(SocketModeResponse(envelope_id=request.envelope_id))
        if request.type != "interactive" or not isinstance(request.payload, dict):
            return
        payload = request.payload
        if payload.get("type") != "block_actions":
            return
        user = payload.get("user")
        who = _text(user.get("id")) if isinstance(user, dict) else ""
        actions = payload.get("actions")
        for action in actions if isinstance(actions, list) else []:
            if isinstance(action, dict):
                clicker.handle(who, _text(action.get("action_id")), _text(action.get("value")))

    return listen
