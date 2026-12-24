# Lab 16: sessions that end, and limits that hold

> **Status 2026-12-24:** every proof is done. SPEC-017-R1 to R10 are proved by tests in CI, and
> SPEC-017-R11 by one session on Azure with a real Entra sign-in (below).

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

Run on 2026-12-24, with the signed image built from main `3d9a2c6` (staging's pin was moved to it
by a pull request first, because the VM runs only the image its digest names). The gateway's idle
limit was set to 2 minutes and the cap to 2 with `kubectl set env` on the VM, for the proof only;
nothing was committed and both were removed afterwards.

Playwright signed the test user in through Microsoft Entra in three isolated browser contexts
(A, B, C) and asked `/api/me` as each:

| Step | Result |
|---|---|
| A and B signed in | both 200 |
| C signed in (a third session, cap is 2) | 200; then A got **401** (the oldest was dropped), B 200, C 200 |
| B left alone for about 150 s; C asked every 50 s | B **401** (idle, SPEC-017-R1); C 200 each time |

What it did not prove live: the removal from the allow-list (R3) and the rate and daily limits
(R6, R7) are proved by tests only. **Found live:** the log lines of R9 did not show in
`kubectl logs` while the pod ran, because a container's output is buffered and `print` was not
flushed. Fixed in the code (the default log flushes); it reaches the VM with the next image.

## Measured

One session, about 2 hours of VM time (about ₹30), the test user from Lab 12 reused.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| 429 on `/login` during a demo | Behind `kubectl port-forward` every caller shares one address; wait the `Retry-After` seconds or raise `WEB_AUTH_PER_MINUTE`. |
| Signed out after a restart | Sessions are in memory by design; sign in again. |
| 403 "this account is not allowed" | The person is not on `WEB_ALLOWED_USERS`; add them and restart the gateway. |
