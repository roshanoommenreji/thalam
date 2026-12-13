"""The real turn: the input screen and the chat graph, run as the read-only agent role."""

from collections.abc import Callable
from threading import Lock
from typing import Any

from thalam_agent.chat import ask
from thalam_agent.screen import Checker
from thalam_agent.store import AuditRow

Emit = Callable[[str, Any], None]


def make_run_turn(app: Any, screen: Checker, audit: Callable[[AuditRow], None], model_name: str,
                  lock: Lock) -> Callable[[str, str, str, Emit], None]:
    def run(user: str, question: str, thread: str, emit: Emit) -> None:
        with lock:  # the checkpointer shares one Postgres connection: one turn at a time
            ask(app, question, user=user, thread=thread, model_name=model_name, audit=audit,
                show=lambda text: None, screen=screen, observe=emit)

    return run
