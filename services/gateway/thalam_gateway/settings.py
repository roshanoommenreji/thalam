"""The gateway's settings. All from .env (rule 6): the tenant, the client, the secret and the
allow-list are addresses and credentials, and none of them is in git."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    tenant: str
    client_id: str
    client_secret: str
    origin: str  # e.g. http://localhost:8000: no trailing slash
    allowed: frozenset[str]  # lower-cased UPNs, emails or object ids; empty admits nobody
    session_minutes: int = 480
    max_question: int = 1000
    per_minute: int = 10
    idle_minutes: int = 30
    max_sessions: int = 3
    per_day: int = 200
    auth_per_minute: int = 20
    max_pending: int = 1000

    @property
    def secure_cookie(self) -> bool:
        return self.origin.startswith("https://")

    @property
    def redirect_uri(self) -> str:
        return f"{self.origin}/auth/callback"


def from_env(read: Callable[[str], str]) -> Settings:
    def number(key: str, default: int) -> int:
        try:
            return int(read(key))
        except Exception:  # missing or not a number: the default holds
            return default

    try:
        allowed = frozenset(a.strip().lower() for a in read("WEB_ALLOWED_USERS").split(",")
                            if a.strip())
    except Exception:
        allowed = frozenset()
    try:
        origin = read("WEB_ORIGIN").rstrip("/")
    except Exception:
        origin = "http://localhost:8000"
    return Settings(read("ENTRA_TENANT_ID"), read("ENTRA_CLIENT_ID"), read("ENTRA_CLIENT_SECRET"),
                    origin, allowed, number("WEB_SESSION_MINUTES", 480),
                    number("WEB_MAX_QUESTION", 1000), number("WEB_QUESTIONS_PER_MINUTE", 10),
                    number("WEB_SESSION_IDLE_MINUTES", 30), number("WEB_MAX_SESSIONS_PER_USER", 3),
                    number("WEB_QUESTIONS_PER_DAY", 200), number("WEB_AUTH_PER_MINUTE", 20),
                    number("WEB_MAX_PENDING_LOGINS", 1000))
