# covers: SPEC-017-R10
from __future__ import annotations

from pathlib import Path

from thalam_gateway.settings import from_env

ROOT = Path(__file__).resolve().parents[3]
KEYS = {
    "WEB_SESSION_IDLE_MINUTES": "30", "WEB_MAX_SESSIONS_PER_USER": "3",
    "WEB_QUESTIONS_PER_DAY": "200", "WEB_AUTH_PER_MINUTE": "20", "WEB_MAX_PENDING_LOGINS": "1000",
}


def reader(values: dict[str, str]):  # type: ignore[no-untyped-def]
    def read(key: str) -> str:
        return values[key]
    return read


def test_new_limits_default() -> None:
    base = {"ENTRA_TENANT_ID": "t", "ENTRA_CLIENT_ID": "c", "ENTRA_CLIENT_SECRET": "s"}
    got = from_env(reader(base))
    assert (got.idle_minutes, got.max_sessions, got.per_day, got.auth_per_minute,
            got.max_pending) == (30, 3, 200, 20, 1000)
    bad = from_env(reader({**base, **{k: "lots" for k in KEYS}}))
    assert bad.idle_minutes == 30 and bad.per_day == 200  # a bad value falls back
    set_ = from_env(reader({**base, "WEB_SESSION_IDLE_MINUTES": "5"}))
    assert set_.idle_minutes == 5


def test_env_example_documents_every_new_limit() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for key, default in KEYS.items():
        assert f"{key}={default}" in text
