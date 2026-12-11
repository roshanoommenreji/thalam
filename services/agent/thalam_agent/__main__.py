"""`make chat` (SPEC-003-R1): python -m thalam_agent [question] [--thread NAME] [--today DATE].

Exit codes: 0 answered; 1 the model or Postgres is unavailable, or a step could not be recorded;
2 bad input or a missing setting.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from datetime import date

import psycopg
from sqlalchemy.exc import SQLAlchemyError
from thalam_shared.console import utf8_output
from thalam_shared.env import MissingSetting, setting

from thalam_agent import store
from thalam_agent.chat import AuditFailed, ask, thread_id
from thalam_agent.flow import Deps, build
from thalam_agent.jira import LiveJira
from thalam_agent.model import ModelUnavailable, OllamaModel


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_agent")
    parser.add_argument("question", nargs="?", default="")
    parser.add_argument("--thread", default="default")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)
    try:
        user = getpass.getuser()
        thread_id(user, args.thread)
        model = OllamaModel(setting("LLM_LOCAL_MODEL"), setting("LLM_LOCAL_BASE_URL"))
        jira = LiveJira(setting("JIRA_SANDBOX_CLOUD_ID"), setting("JIRA_SANDBOX_EMAIL"),
                        setting("JIRA_READ_TOKEN"))
        with store.checkpointer() as saver:
            app = build(Deps(model, store.read_graph, store.release_keys, jira, args.today), saver)

            def one(question: str) -> None:
                ask(app, question, user=user, thread=args.thread, model_name=model.name,
                    audit=store.write_audit, show=lambda text: print(text, flush=True))

            if args.question:
                one(args.question)
                return 0
            print("Ask about releases. An empty line ends.")
            while True:
                try:
                    question = input("you> ").strip()
                except (EOFError, KeyboardInterrupt):
                    return 0
                if not question:
                    return 0
                one(question)
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except ModelUnavailable:
        print("the local model is not available: is Ollama running, and is LLM_LOCAL_MODEL "
              "pulled? `make ask` still works", file=sys.stderr)
        return 1
    except AuditFailed:
        print("a step could not be recorded, so it is not shown", file=sys.stderr)
        return 1
    except (SQLAlchemyError, psycopg.Error):  # not printed: can hold the address and a statement
        print("Postgres is not reachable as thalam_agent: run `make db-up`, `make migrate`, "
              "`make db-roles` and `make load`", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
