"""The gateway: sign-in, the session, and the one question route (SPEC-005-R1 to R5, R11, R12).

Layers a request passes, in order: the security headers, the session cookie, the Origin and CSRF
checks, the question length, the rate limit, the input screen (inside `run_turn`), the graph."""

import json
import queue
import secrets
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from thalam_agent.untrusted import printable

from thalam_gateway.limits import RateLimit
from thalam_gateway.oidc import Oidc, SignInRefused
from thalam_gateway.sessions import Session, Sessions
from thalam_gateway.settings import Settings
from thalam_gateway.wire import wire

Emit = Callable[[str, Any], None]
RunTurn = Callable[[str, str, str, Emit], None]

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; "
       "object-src 'none'")
FAILED = "Something went wrong and this question was not answered."
_DONE = object()


class AskBody(BaseModel):
    question: str
    thread: str = "web"


def say(text: str) -> None:
    """The default log: flushed, because a container's stdout is block-buffered and an unflushed
    line never reaches `kubectl logs` while the pod runs (found live, SPEC-017-R9)."""
    print(text, flush=True)


def sse(kind: str, payload: dict[str, Any]) -> str:
    return f"event: {kind}\ndata: {json.dumps(payload)}\n\n"


def one_error(text: str) -> StreamingResponse:
    body = sse("error", {"text": text}) + sse("done", {})
    return StreamingResponse(iter([body]), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store"})


def events(run_turn: RunTurn, user: str, body: AskBody,
           log: Callable[[str], None]) -> Iterator[str]:
    """The turn runs in a worker thread and each event leaves as soon as it is emitted, so the
    facts reach the page before the model has phrased anything (SPEC-005-R11). The order is
    whatever `chat.ask` emits (screen, facts, summary or note); `done` always comes last."""
    lines: queue.Queue[Any] = queue.Queue()

    def emit(kind: str, payload: Any) -> None:
        lines.put(sse(kind, wire(kind, payload)))

    def work() -> None:
        try:
            run_turn(user, body.question, body.thread, emit)
        except Exception as exc:  # the class is logged here, never sent
            log(f"turn failed: {type(exc).__name__}")
            lines.put(sse("error", {"text": FAILED}))
        finally:
            lines.put(_DONE)

    threading.Thread(target=work, daemon=True).start()
    while (item := lines.get()) is not _DONE:
        yield item
    yield sse("done", {})


ReadNotice = Callable[[str, str], str]


def create_app(settings: Settings, oidc: Oidc, sessions: Sessions, run_turn: RunTurn,
               static_dir: Path | None = None, log: Callable[[str], None] = say,
               read_notice: ReadNotice | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    limit = RateLimit(settings.per_minute)
    daily = RateLimit(settings.per_day, window=86400)
    sign_ins = RateLimit(settings.auth_per_minute)
    sessions.on_drop = lambda reason, oid: log(f"session ended: reason={reason} oid={oid}")

    def too_many(reason: str, who: str, wait: int, text: str) -> Response:
        """One log line (reason and id, never a cookie or token) and a 429 (SPEC-017-R6, R7, R9)."""
        log(f"refused: reason={reason} id={who}")
        return PlainTextResponse(text, status_code=429, headers={"Retry-After": str(wait)})

    def admitted(session: Session) -> bool:
        who = session.identity
        return who.login in settings.allowed or who.oid.lower() in settings.allowed

    @app.middleware("http")
    async def headers(request: Request, call_next: Callable[..., Any]) -> Response:
        response: Response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/api") or request.url.path in ("/login", "/auth/callback"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def current(request: Request) -> Session:
        found = sessions.get(request.cookies.get("sid"))
        if found is None:
            raise HTTPException(401, "sign in first")
        if not admitted(found):  # SPEC-017-R3: the allow-list is read on every request
            sessions.drop_user(found.identity.oid, "removed")
            raise HTTPException(403, "this account is not allowed")
        return found

    def guarded(request: Request, session: Session) -> None:
        origin = request.headers.get("origin", "")
        token = request.headers.get("x-csrf-token", "")
        if origin != settings.origin or not secrets.compare_digest(token, session.csrf):
            raise HTTPException(403, "the request did not come from this page")

    @app.get("/healthz")
    def healthz() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/login")
    def login(request: Request) -> Response:
        address = request.client.host if request.client else "unknown"
        if not sign_ins.allow(address):
            return too_many("rate", address, sign_ins.retry_after(address), "Too many sign-ins.")
        return RedirectResponse(oidc.start(), status_code=302)

    @app.get("/auth/callback")
    def callback(request: Request, code: str = "", state: str = "") -> Response:
        address = request.client.host if request.client else "unknown"
        if not sign_ins.allow(address):
            return too_many("rate", address, sign_ins.retry_after(address), "Too many sign-ins.")
        try:
            who = oidc.finish(code, state)
        except SignInRefused as exc:
            return PlainTextResponse(str(exc), status_code=400)
        if who.login not in settings.allowed and who.oid.lower() not in settings.allowed:
            return PlainTextResponse("this account is not allowed", status_code=403)
        sid, made = sessions.open(who)
        reply = RedirectResponse("/", status_code=302)
        reply.set_cookie("sid", sid, httponly=True, samesite="lax", secure=settings.secure_cookie,
                         max_age=int(made.expires - sessions.clock()), path="/")
        return reply

    @app.get("/api/me")
    def me(session: Annotated[Session, Depends(current)]) -> dict[str, str]:
        who = session.identity
        return {"user": who.login, "name": who.name, "csrf": session.csrf}

    @app.post("/logout", status_code=204)
    def logout(request: Request, session: Annotated[Session, Depends(current)]) -> Response:
        guarded(request, session)
        sessions.drop(request.cookies.get("sid"))
        reply = Response(status_code=204)
        reply.delete_cookie("sid", path="/")
        return reply

    @app.post("/api/ask")
    def ask(body: AskBody, request: Request,
            session: Annotated[Session, Depends(current)]) -> Response:
        guarded(request, session)
        user = session.identity.oid
        if len(body.question) > settings.max_question:
            return one_error(f"Questions are limited to {settings.max_question} characters.")
        if not limit.allow(user):
            return one_error("Too many questions: wait a moment.")
        if not daily.allow(user):
            return too_many("daily", user, daily.retry_after(user),
                            "The daily question limit is reached. Try again later.")
        return StreamingResponse(events(run_turn, user, body, log), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.get("/api/thread/{thread}/notice")
    def thread_notice(thread: str, session: Annotated[Session, Depends(current)]) -> dict[str, str]:
        """What the chat says once its proposal has an outcome; empty while it still waits. A
        read only: the key is the signed-in account plus the thread name (SPEC-008-R9)."""
        if read_notice is None:
            raise HTTPException(404, "no such thread")
        try:
            return {"text": printable(read_notice(session.identity.oid, thread))}
        except ValueError:
            raise HTTPException(404, "no such thread") from None

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")
    return app
