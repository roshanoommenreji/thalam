"""`make approver`: python -m thalam_approver (SPEC-008-R1, R5, R7, R8).

Connects to Slack over Socket Mode (outbound only: no port is opened), then every few seconds looks
at the open proposals and posts what is due, while button clicks arrive on the socket. It writes
only `approval_notice` rows and `decision` rows (through the same code `make decide` uses), as the
database role `thalam_approver`. It holds no model key and no Jira or ServiceNow credential.

If it is stopped, proposals stay open, `make decide` still works, and the cards go out when it is
started again. Exit codes: 0 stopped by hand; 1 Postgres unreachable; 2 bad input or a missing
setting.
"""

from __future__ import annotations

import sys
import time

import psycopg
from slack_sdk import WebClient
from slack_sdk.socket_mode import SocketModeClient
from sqlalchemy.exc import SQLAlchemyError
from thalam_shared.approval import Approvers, Timings, four_eyes_note, four_eyes_on
from thalam_shared.console import utf8_output
from thalam_shared.db import engine
from thalam_shared.env import MissingSetting, setting
from thalam_shared.proposals import expiry_minutes

from thalam_approver.alerts import AlertLoop, lines_from_settings
from thalam_approver.clicks import Clicker
from thalam_approver.listener import make_listener
from thalam_approver.loop import Loop
from thalam_approver.slack_io import WebSlack

PAUSE_SECONDS = 10
PLACEHOLDERS = frozenset({"", "placeholder"})


def _real(name: str) -> str:
    value = setting(name)
    if value in PLACEHOLDERS or "<" in value:
        raise MissingSetting(name)
    return value


def _optional(name: str) -> str:
    try:
        return setting(name)
    except MissingSetting:
        return ""


def main() -> int:
    utf8_output()
    try:
        bot, app, channel = _real("SLACK_BOT_TOKEN"), _real("SLACK_APP_TOKEN"), _real(
            "SLACK_CHANNEL_ID")
        minutes = expiry_minutes()
        timings = Timings.from_values(_optional("APPROVAL_REMINDER_MINUTES"),
                                      _optional("APPROVAL_ESCALATE_MINUTES"), minutes)
        approvers = Approvers.parse(_optional("SLACK_APPROVERS"))
        wanted, where = _optional("APPROVAL_FOUR_EYES"), _optional("THALAM_ENV")
        note = four_eyes_note(setting=wanted, env=where)
        web = WebClient(token=bot)
        slack = WebSlack(web)

        def begin():  # type: ignore[no-untyped-def]
            return engine("approver").begin()

        clicker = Clicker(begin, slack, approvers, minutes,
                          four_eyes=four_eyes_on(setting=wanted, env=where), channel=channel)
        loop = Loop(begin, slack, channel, timings, minutes)
        alerts = AlertLoop(begin, slack, channel, lines_from_settings())
        socket = SocketModeClient(app_token=app, web_client=web)
        socket.socket_mode_request_listeners.append(make_listener(clicker))
        print(f"approver: reminder {timings.reminder} min, louder {timings.escalate} min, "
              f"expires {timings.expire} min", flush=True)
        if approvers.problem:
            print(f"approver: {approvers.problem}: every click will be refused", flush=True)
        if note:
            print(f"approver: {note}", flush=True)
        socket.connect()
        print("approver: listening (outbound only). Stop it with Ctrl+C.", flush=True)
        try:
            while True:
                for line in loop.step():
                    print(line, flush=True)
                try:  # alerts on the app never stop an approval card (SPEC-019-R5)
                    for line in alerts.step():
                        print(line, flush=True)
                except Exception as exc:  # noqa: BLE001
                    print(f"alerts: round failed ({type(exc).__name__}); will try again",
                          flush=True)
                time.sleep(PAUSE_SECONDS)
        except KeyboardInterrupt:
            print("approver: stopped", flush=True)
            socket.close()
            return 0
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (SQLAlchemyError, psycopg.Error):
        print("Postgres is not reachable: run `make db-up`", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
