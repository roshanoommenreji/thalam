"""`make chat` (SPEC-003-R1): python -m thalam_agent [question] [--thread NAME] [--today DATE].

Exit codes: 0 answered; 1 the model or Postgres is unavailable, or a step could not be recorded;
2 bad input or a missing setting.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable
from datetime import date

import psycopg
from sqlalchemy.exc import SQLAlchemyError
from thalam_shared.console import utf8_output
from thalam_shared.env import MissingSetting, setting
from thalam_shared.notes_age import notes_max_age_minutes
from thalam_shared.proposals import expiry_minutes, readiness_max_age_minutes

from thalam_agent import store, tracing
from thalam_agent.calls import Recorded
from thalam_agent.chat import AuditFailed, ask, thread_id
from thalam_agent.cost import cost_usd, parse_budget
from thalam_agent.dora import PostgresDora
from thalam_agent.flow import Deps, build
from thalam_agent.hosted import make_hosted
from thalam_agent.jira import LiveJira
from thalam_agent.model import Model, ModelUnavailable, OllamaModel
from thalam_agent.notes import PostgresNotes
from thalam_agent.proposals import PostgresProposals
from thalam_agent.readiness import PostgresReadiness
from thalam_agent.router import Cap, PickRouter
from thalam_agent.screen import ClosedScreen
from thalam_agent.screen.load import load_screen
from thalam_agent.sources import knowledge_from, servicenow_from
from thalam_agent.watches import PostgresWatches

HOSTED_PROVIDER = "foundry-anthropic"  # the only hosted provider this program speaks
FLUSH_SECONDS = 2.0  # traces are sent at exit; a slow collector never holds the answer longer


def routes_from(raw: str) -> frozenset[str]:
    """The steps that may use the hosted model. Only the pick is allowed (SPEC-004-R4)."""
    if not raw.strip():
        return frozenset()
    if raw.strip() != "pick":
        raise ValueError("LLM_HOSTED_ROUTES may only be empty or 'pick'")
    return frozenset({"pick"})


def build_models(
    read: Callable[[str], str], *, thread: str, local: Model, notice: Callable[[str], None]
) -> tuple[PickRouter, Recorded]:
    """(the pick model, the phrase model). Both record every call. With no routes set, nothing
    hosted is read, built or contacted: the pick router only has the local model (R8)."""

    def recorded(model: Model, purpose: str, provider: str) -> Recorded:
        return Recorded(model, purpose=purpose, provider=provider, thread=thread,
                        write=store.write_call, price=cost_usd)

    try:
        routes = routes_from(read("LLM_HOSTED_ROUTES"))
    except MissingSetting:
        routes = frozenset()
    pick_local = recorded(local, "pick", "local")
    phrase_local = recorded(local, "phrase", "local")
    if "pick" not in routes:
        return PickRouter(pick_local, None, None, notice), phrase_local
    if read("LLM_HOSTED_PROVIDER") != HOSTED_PROVIDER:
        raise ValueError(f"LLM_HOSTED_PROVIDER must be {HOSTED_PROVIDER} to route the pick")
    budget = parse_budget(read("LLM_MONTHLY_TOKEN_BUDGET_USD"))
    hosted = recorded(
        make_hosted(read("ANTHROPIC_FOUNDRY_RESOURCE"), read("ANTHROPIC_FOUNDRY_API_KEY"),
                    read("LLM_HOSTED_MODEL")),
        "pick", "hosted")
    cap = Cap(budget, store.month_spend, cost_usd)
    return PickRouter(pick_local, hosted, cap, notice), phrase_local


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(prog="thalam_agent")
    parser.add_argument("question", nargs="?", default="")
    parser.add_argument("--thread", default="default")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)
    tracing.setup_from_env(setting)  # off unless Langfuse is set (SPEC-004-R11)
    try:
        user = getpass.getuser()
        thread_id(user, args.thread)
        local = OllamaModel(setting("LLM_LOCAL_MODEL"), setting("LLM_LOCAL_BASE_URL"))
        pick_model, phrase_model = build_models(
            setting, thread=args.thread, local=local, notice=lambda text: print(text, flush=True))
        jira = LiveJira(setting("JIRA_SANDBOX_CLOUD_ID"), setting("JIRA_SANDBOX_EMAIL"),
                        setting("JIRA_READ_TOKEN"))
        with store.checkpointer() as saver:
            deps = Deps(phrase_model, store.read_graph, store.release_keys, jira, args.today,
                        pick_model=pick_model, snow=servicenow_from(setting),
                        kb=knowledge_from(setting),
                        proposals=PostgresProposals(expiry_minutes()),
                        readiness=PostgresReadiness(readiness_max_age_minutes()),
                        notes=PostgresNotes(notes_max_age_minutes()),
                        watches=PostgresWatches(), dora=PostgresDora())
            app = build(deps, saver)
            screen = load_screen(setting, lambda: list(store.read_graph().components))
            if isinstance(screen, ClosedScreen):
                print("the input screen did not load (run `make screen-models`), so every "
                      "question will be refused", file=sys.stderr)

            def one(question: str) -> None:
                ask(app, question, user=user, thread=args.thread, model_name=local.name,
                    audit=store.write_audit, show=lambda text: print(text, flush=True),
                    screen=screen)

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
    except ValueError as exc:  # includes BadBudget and a bad LLM_HOSTED_ROUTES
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
    finally:
        tracing.flush(FLUSH_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
