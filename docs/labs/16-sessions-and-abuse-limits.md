# Lab 16: sessions that end, and limits that hold

> **Status 2026-12-24:** SPEC-017-R1 to R10 are proved by tests in CI (no VM, no cost).
> SPEC-017-R11, the live proof on the VM with a real Entra sign-in, is _not run yet_.

What this proves: a signed-in web chat session ends when it is idle or old, ends when the person
is removed or signs out, and is capped at three per person; and the gateway refuses a loop that
hammers sign-in or asks too many questions. [SPEC-017](../specs/SPEC-017-phase-8-sessions-and-abuse-limits.md),
[ADR-0030](../adr/0030-phase-8-gateway-session-and-abuse-limits.md).

## Settings (`.env`; the defaults are in `.env.example`)

| Setting | Default | Meaning |
|---|---|---|
| `WEB_SESSION_IDLE_MINUTES` | 30 | no request for this long ends the session |
| `WEB_SESSION_MINUTES` | 480 | absolute life; use never extends it |
| `WEB_MAX_SESSIONS_PER_USER` | 3 | a further sign-in deletes the oldest |
| `WEB_QUESTIONS_PER_MINUTE` | 10 | existing |
| `WEB_QUESTIONS_PER_DAY` | 200 | rolling 24 hours, 429 past it |
| `WEB_AUTH_PER_MINUTE` | 20 | `/login` and `/auth/callback`, per client address |
| `WEB_MAX_PENDING_LOGINS` | 1000 | sign-ins in progress |

## Run the tests

```
uv run pytest -q services/gateway
```

`test_sessions.py` (idle, absolute, cap, pending table), `test_session_limits.py` (removal, logout
replay, sign-in rate, log lines), `test_daily_budget.py`, `test_settings.py`.

## Live proof on the VM (SPEC-017-R11)

_not run yet_

Plan: `make staging-up`, then set `WEB_SESSION_IDLE_MINUTES=2` and `WEB_MAX_SESSIONS_PER_USER=2`
for the proof only. Sign in as the test user in three isolated browser contexts: the third sign-in
ends the first. Leave one context idle for 3 minutes: its next request is sent to sign in. Remove
the test user from the allow-list, restart the gateway, and see the sign-in refused.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| 429 on `/login` during a demo | Behind `kubectl port-forward` every caller shares one address; wait the `Retry-After` seconds or raise `WEB_AUTH_PER_MINUTE`. |
| Signed out after a restart | Sessions are in memory by design; sign in again. |
| 403 "this account is not allowed" | The person is not on `WEB_ALLOWED_USERS`; add them and restart the gateway. |
