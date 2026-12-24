# ADR-0030 — Gateway sessions: idle timeout, session cap, and which limits

- **Status:** Accepted (with SPEC-017, approved by Roshan 2026-12-24)
- **Date:** 2026-12-24
- **Deciders:** Roshan
- **Story:** THL-8 · [SPEC-017](../specs/SPEC-017-phase-8-sessions-and-abuse-limits.md) · [ADR-0005](0005-layered-guardrails.md)

## Context

The web chat's sessions had one control: an absolute 8-hour expiry. A laptop left open stayed
signed in for hours, a person taken off the allow-list kept access until their session ended, and
nothing limited the sign-in endpoints or a person's questions a day.

## What real teams do

1. **Idle and absolute timeouts, server-side sessions, a cap on concurrent sessions** (OWASP Session
   Management Cheat Sheet). Standard for a web app with a server-held session.
2. **Short-lived signed tokens (JWT) with refresh tokens.** Needs a revocation list to end a session
   early, so the server ends up holding state anyway.
3. **Leave it to the identity provider** (Entra session lifetime and conditional access). Good as
   a second layer; it does not know about Thalam's own allow-list.

## Decision

1. **Option 1.** 30 minutes idle and 8 hours absolute, both settings. Use moves the idle clock and
   never the absolute one.
2. **The allow-list is read on every request.** A removed person gets 403 and every session of theirs
   is deleted. (A change to `.env` still needs a gateway restart, which signs everyone out.)
3. **At most 3 sessions per person**; a fourth sign-in deletes the oldest.
4. **Limits:** 10 questions a minute (existing), 200 a day per person, 20 sign-in requests a minute
   per client address, and at most 1000 sign-ins in progress. Past a limit: 429 with `Retry-After`.
5. **Client address is the socket peer, never `X-Forwarded-For`.** A header the caller can set must
   not move a limit. Behind `kubectl port-forward` every caller is `127.0.0.1`, so there the limit
   is one shared brake and not a per-person one. That is the honest cost of not trusting the header.
6. **Sessions and counters stay in memory.** One process on one VM (ADR-0025); a restart signs
   everybody out and resets the counts. Revisit with replicas (FS-6).
7. **Every refusal and forced sign-out logs one line** with a reason and an id, never a cookie,
   token or name. Alerts on those lines are SPEC-018.

## Consequences

- A paused approval thread survives a sign-out: its state is in Postgres, not in the session.
- A person who is removed sees a bare error until they are told; the page does not explain it yet.
- No guardrail is weakened: every change here tightens access, and the agent stays read-only.
