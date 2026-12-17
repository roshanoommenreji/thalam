"""Wakes a paused chat when the executor has recorded what happened (SPEC-008-R9).

The graph stopped itself with `interrupt()` after filing a proposal. This loop, inside the web
gateway, reads the `outcome` rows (it may read, never write), and for each one whose chat is still
paused on that very proposal it resumes the thread once with the outcome word. The word is one of
six fixed values the executor wrote; anything else is skipped, so nothing from a person or from
Jira or ServiceNow can reach the chat this way.

If the gateway is down when an outcome arrives, the thread is still paused afterwards and the next
pass resumes it: the outcome stays in the database for six hours. A page that was closed simply
finds the notice when it is opened again.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from sqlalchemy import Connection, text
from thalam_agent.chat import thread_id
from thalam_shared.db import engine
from thalam_shared.outcomes import OUTCOME_WORDS

Outcome = tuple[int, str, str, str]  # (proposal number, filed_by, thread, result)

RECENT = text("""
    SELECT o.proposal_id, p.filed_by, p.thread, o.result
    FROM outcome o JOIN proposal p ON p.id = o.proposal_id
    WHERE o.at > now() - interval '6 hours'
    ORDER BY o.id DESC LIMIT 100
""")


def recent_outcomes(connection: Connection) -> list[Outcome]:
    return [(r[0], r[1], r[2], r[3]) for r in connection.execute(RECENT)]


def outcomes_from_database() -> list[Outcome]:
    with engine("agent").connect() as connection:
        return recent_outcomes(connection)


def resume_once(app: Any, lock: threading.Lock, outcomes: Callable[[], list[Outcome]],
                log: Callable[[str], None] = print) -> list[str]:
    """One pass. Returns a line for each thread it resumed."""
    done: list[str] = []
    for number, filed_by, thread, result in outcomes():
        if result not in OUTCOME_WORDS:
            log(f"proposal {number}: an outcome with no words was skipped")
            continue
        try:
            config: RunnableConfig = {"configurable": {"thread_id": thread_id(filed_by, thread)}}
        except ValueError:
            continue  # a filer or thread that could never have had a chat thread
        try:
            with lock:  # the checkpointer is one connection: one thing at a time
                state = app.get_state(config)
                if "wait" not in state.next:
                    continue
                if int(state.values.get("facts", {}).get("proposal", 0)) != number:
                    continue  # paused, but on a different proposal
                app.invoke(Command(resume=result), config)
        except Exception as exc:  # one bad thread must not stop the rest
            log(f"proposal {number}: resume failed ({type(exc).__name__})")
            continue
        done.append(f"proposal {number}: resumed")
    return done


class Stopper:
    def __init__(self, thread: threading.Thread, stop: threading.Event) -> None:
        self._thread, self._stop = thread, stop

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def alive(self) -> bool:
        return self._thread.is_alive()


def start(app: Any, lock: threading.Lock,
          outcomes: Callable[[], list[Outcome]] = outcomes_from_database,
          every: float = 15.0, log: Callable[[str], None] = print) -> Stopper:
    stop = threading.Event()

    def loop() -> None:
        while not stop.is_set():
            try:
                for line in resume_once(app, lock, outcomes, log):
                    log(f"resumer: {line}")
            except Exception as exc:  # the database being down must not kill the thread
                log(f"resumer: pass failed ({type(exc).__name__})")
            stop.wait(every)

    thread = threading.Thread(target=loop, daemon=True, name="resumer")
    thread.start()
    return Stopper(thread, stop)
