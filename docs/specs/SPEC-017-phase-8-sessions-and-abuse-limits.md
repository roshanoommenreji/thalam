# SPEC-017 — Sessions and abuse limits at the gateway

- **Status:** Built
- **Roadmap phase / Jira:** Phase 8 (slice A of four) · Jira key to be created
- **Approved by / date:** Roshan, 2026-12-24

> One page. `CLAUDE.md` wins over anything written here.
> Phase 8 is split into four specs: **A** this one (sessions, rate limits), **B** context management and
> input/output re-test, **C** app alerting, audit and retention, **D** threat model, red-team pass and
> access review (last, because it checks A to C).

## Intent

Roshan, the only person signed in today, needs the web chat's front door to hold up to a left-open
laptop, a removed colleague and a script in a loop. Today a session has only an absolute 8-hour
expiry. The allow-list is checked once, at sign-in. Nothing caps sessions per user, and nothing
limits the sign-in endpoints. This spec adds the standard controls (OWASP Session Management
Cheat Sheet: idle and absolute timeouts, server-side invalidation, concurrent-session limit).

## Out of scope

- Moving sessions to Postgres or Redis. The gateway is one process on one VM (ADR-0025), so memory
  is right, and a restart signs everybody out (the safe direction). Revisit with replicas
  ([FS-6](../future-scope.md#fs-6--load-balancing-replicas-and-autoscaling)).
- Multi-factor sign-in: Entra does it, and Thalam adds nothing on top.
- Token or context caps per turn, trimming, injection set: spec B. Alerting and audit rows: spec C.
- A limit per model token. The router's $10 cap and the ₹1,000 model budget stay as they are.

## Numbers

Users: 1 to 3 (the allow-list). Sessions: at most 3 per user, so under 10 in memory. New settings
(`.env`, defaults shown; a missing or bad value falls back to the default):
`WEB_SESSION_IDLE_MINUTES=30`, `WEB_SESSION_MINUTES=480` (exists), `WEB_MAX_SESSIONS_PER_USER=3`,
`WEB_QUESTIONS_PER_MINUTE=10` (exists), `WEB_QUESTIONS_PER_DAY=200`, `WEB_AUTH_PER_MINUTE=20`
(per client address), `WEB_MAX_PENDING_LOGINS=1000`. Cost: none (code only). Data: no new personal
data; log lines carry the object id, never a name or token.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Idle and absolute limits? | 30 min idle, 8 h absolute | 2026-12-24 |
| 2 | When does removal from the allow-list take effect? | On the next request | 2026-12-24 |
| 3 | Which limits beyond 10 questions a minute? | Session cap of 3 (Roshan). Per-IP sign-in limit and a daily budget: default, added under "always take the recommended option" | 2026-12-24 |
| 4 | One question at a time per user? | Not added (default: no). A second question while one runs is already serialised by the thread's lock | 2026-12-24 |
| 5 | Behind `kubectl port-forward` every client is `127.0.0.1`, so the per-IP limit is really one shared limit. Do we trust `X-Forwarded-For`? | No: a header the client can set must not move a limit (default). The shared limit is a brake, not a per-person limit | 2026-12-24 |

## Requirements

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-017-R1 | A session unused for `WEB_SESSION_IDLE_MINUTES` is gone: the next request gets 401 and the session is deleted. Each accepted request moves the idle clock | `services/gateway/tests/test_sessions.py::test_idle_session_expires` |
| SPEC-017-R2 | The absolute limit is not extended by use: a session that is used constantly still ends at `WEB_SESSION_MINUTES` after sign-in | `services/gateway/tests/test_sessions.py::test_absolute_limit_holds_under_use` |
| SPEC-017-R3 | The allow-list is checked on every request, not only at sign-in. A user no longer on it gets 403 on the next request and every session of theirs is deleted | `services/gateway/tests/test_session_limits.py::test_removed_user_loses_the_session` |
| SPEC-017-R4 | Sign-out deletes the session on the server: replaying the old cookie after `/logout` gets 401 | `services/gateway/tests/test_session_limits.py::test_logout_ends_the_session_for_a_replayed_cookie` |
| SPEC-017-R5 | At most `WEB_MAX_SESSIONS_PER_USER` sessions per user. A further sign-in deletes the oldest session | `services/gateway/tests/test_sessions.py::test_fourth_sign_in_drops_the_oldest` |
| SPEC-017-R6 | A user may ask at most `WEB_QUESTIONS_PER_DAY` questions in a rolling 24 hours. Past it: 429 with a plain message and `Retry-After`. The per-minute limit (SPEC-005-R5) still applies | `services/gateway/tests/test_daily_budget.py::test_daily_budget` |
| SPEC-017-R7 | `/auth/login` and `/auth/callback` are limited to `WEB_AUTH_PER_MINUTE` per client address (the socket peer, never a header). Past it: 429 with `Retry-After` | `services/gateway/tests/test_session_limits.py::test_sign_in_endpoints_are_rate_limited` |
| SPEC-017-R8 | The table of sign-ins in progress holds at most `WEB_MAX_PENDING_LOGINS` entries: expired ones are purged first, then the oldest is evicted | `services/gateway/tests/test_sessions.py::test_pending_table_is_capped` |
| SPEC-017-R9 | Every refusal and forced sign-out (idle, removed, evicted, rate, daily) writes one log line with a reason and the object id, and never a cookie, token or name | `services/gateway/tests/test_session_limits.py::test_refusals_are_logged_without_secrets` |
| SPEC-017-R10 | The new settings are documented in `.env.example` with the defaults above, and a bad value falls back to the default | `services/gateway/tests/test_settings.py::test_new_limits_default` |
| SPEC-017-R11 | On the staging VM, with a real Entra sign-in: an idle session is refused after the idle time, and a second browser's fourth sign-in ends the first. The idle and cap values are shortened by `.env` for the proof only | live: `docs/labs/16-sessions-and-abuse-limits.md` |

## Failure and safety

- **Down or wrong:** a too-short idle limit signs people out; the cost is a new sign-in, and a
  paused approval thread is saved server-side in Postgres, so nothing is lost. Settings are
  turned off by raising the numbers in `.env` and restarting the gateway. A change to the
  allow-list also needs a restart on the VM, because settings are read at start; the restart
  signs everybody out anyway.
- **Noticed:** the log lines of R9 are the signal. Metrics and an alert on them are spec C.
- **Non-negotiables:** the agent stays read-only (rule 3): nothing here gives it a write path.
  Rule 4: chat text is still data; this spec changes who may send it. Rule 6: no new secrets.
  This is a tightening, so no guardrail is weakened and no ADR is needed for that; an ADR records the
  idle and cap numbers and the "no `X-Forwarded-For`" call.
- **Honest limit:** limits live in memory, so a restart resets the daily count. The model's own
  budget caps stay the hard stop.

## Done when

The Phase 8 lines for session management and rate limiting are ticked in `ROADMAP.md`; R1 to R10
pass in CI; R11 is proved on the VM and recorded in Lab 16; ADR, journal, README and dashboard
are updated.

## Measured (filled in at the end)

Hours: about 4 (spec, build, one VM session). Defects found live: 1 (the log lines were buffered and
not visible in `kubectl logs`; fixed with a flushed default log). The spec caught the gap that the
allow-list was checked only at sign-in, which the old code never tested.
