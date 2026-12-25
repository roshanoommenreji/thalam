"""`make web`: serve the chat on 127.0.0.1 only. A laptop, never 0.0.0.0 (Phase 7 deploys it)."""

import sys
import time
from datetime import date
from pathlib import Path
from threading import Lock

import httpx
import psycopg
import uvicorn
from sqlalchemy.exc import SQLAlchemyError
from thalam_agent import store, tracing
from thalam_agent.__main__ import build_models
from thalam_agent.dora import PostgresDora
from thalam_agent.flow import Deps, build
from thalam_agent.jira import LiveJira
from thalam_agent.model import ModelUnavailable, OllamaModel
from thalam_agent.notes import PostgresNotes
from thalam_agent.proposals import PostgresProposals
from thalam_agent.readiness import PostgresReadiness
from thalam_agent.screen import ClosedScreen
from thalam_agent.screen.load import load_screen
from thalam_agent.sources import knowledge_from, servicenow_from
from thalam_agent.watches import PostgresWatches
from thalam_shared.env import MissingSetting, setting
from thalam_shared.notes_age import notes_max_age_minutes
from thalam_shared.proposals import expiry_minutes, readiness_max_age_minutes

from thalam_gateway import resumer
from thalam_gateway.app import create_app
from thalam_gateway.oidc import Oidc
from thalam_gateway.sessions import Sessions
from thalam_gateway.settings import from_env
from thalam_gateway.turn import make_read_notice, make_run_turn

WEB_DIR = Path(__file__).resolve().parents[3] / "web" / "dist"
PORT = 8000


def main() -> int:
    tracing.setup_from_env(setting)
    try:
        settings = from_env(setting)
        local = OllamaModel(setting("LLM_LOCAL_MODEL"), setting("LLM_LOCAL_BASE_URL"))
        pick_model, phrase_model = build_models(setting, thread="web", local=local,
                                                notice=lambda text: print(text, flush=True))
        jira = LiveJira(setting("JIRA_SANDBOX_CLOUD_ID"), setting("JIRA_SANDBOX_EMAIL"),
                        setting("JIRA_READ_TOKEN"))
        started = time.monotonic()
        screen = load_screen(setting, lambda: list(store.read_graph().components))
        if isinstance(screen, ClosedScreen):
            print("the input screen did not load (run `make screen-models`), so every question "
                  "will be refused", file=sys.stderr)
        else:
            print(f"input screen ready in {time.monotonic() - started:.0f} s", flush=True)
        sessions = Sessions(settings.session_minutes, idle_minutes=settings.idle_minutes,
                            max_per_user=settings.max_sessions,
                            max_pending=settings.max_pending)
        with store.checkpointer() as saver, httpx.Client(timeout=10) as http:
            deps = Deps(phrase_model, store.read_graph, store.release_keys, jira, date.today(),
                        pick_model=pick_model, snow=servicenow_from(setting),
                        kb=knowledge_from(setting),
                        proposals=PostgresProposals(expiry_minutes()),
                        readiness=PostgresReadiness(readiness_max_age_minutes()),
                        notes=PostgresNotes(notes_max_age_minutes()),
                        watches=PostgresWatches(), dora=PostgresDora())
            graph, lock = build(deps, saver), Lock()  # one lock: the checkpointer is one connection
            run = make_run_turn(graph, screen, store.write_audit, local.name, lock)
            app = create_app(settings, Oidc(settings, http, sessions), sessions, run, WEB_DIR,
                             read_notice=make_read_notice(graph, lock))
            if not WEB_DIR.is_dir():
                print("no web/dist yet: run `make web-build` for the page", file=sys.stderr)
            wake = resumer.start(graph, lock)
            try:
                uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
            finally:
                wake.stop()
        return 0
    except MissingSetting as exc:
        print(f"set {exc.args[0]} in .env (see .env.example)", file=sys.stderr)
        return 2
    except ModelUnavailable:
        print("the local model is not available: is Ollama running?", file=sys.stderr)
        return 1
    except (SQLAlchemyError, psycopg.Error):
        print("Postgres is not reachable as thalam_agent: run `make db-up` first", file=sys.stderr)
        return 1
    finally:
        tracing.flush(2.0)


if __name__ == "__main__":
    raise SystemExit(main())
