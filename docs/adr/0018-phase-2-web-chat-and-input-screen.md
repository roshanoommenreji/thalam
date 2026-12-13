# ADR-0018 — Phase 2, slice 3: a web chat behind an Entra login, and an input screen before any model

- **Status:** Accepted
- **Date:** 2026-12-13 (decisions dated 2026-12-13, in [SPEC-005](../specs/SPEC-005-phase-2-web-chat-and-input-screen.md))
- **Deciders:** Roshan (SPEC-005 open questions 1–8, and the proposals for 9–12 on approval)
- **Story:** THL-3 · built on one branch and merged once, at the end · the contracts that now describe
  it are K1, K3 and K9 ([ACR-006](../../blueprint/changes/ACR-006-audit-screen-and-gateway.md), ARCH-2.3)

## Context

1. **The user was the operating-system login.** [ADR-0016](0016-phase-2-chat-agent-shape.md) put the
   OS user name in the audit row because nothing better existed. A release manager's company already
   knows who they are.
2. **Nothing looked at a question before a model did.** [ADR-0005](0005-layered-guardrails.md) asks
   for personal-data redaction, an injection check and a topic rail at the door. Questions can now come
   from a browser, and a hosted model (off by default) is outside the laptop.
3. **A surface was chosen but never built.** [ADR-0007](0007-chat-surfaces.md) said web chat and left
   the page to a spike.
4. **The cost ceiling still applies** ([ADR-0013](0013-cost-ceiling-1500-inr.md)), and the agent still
   never writes ([CLAUDE.md rule 3](../../CLAUDE.md)).

## Decision

1. **Sign-in is Microsoft Entra ID, by OIDC authorisation code with PKCE**, a random `state` and a
   `nonce`. The gateway checks the ID token's signature against the tenant's published keys, its
   issuer, its audience (our client id), its expiry and the nonce, then **keeps nothing of it**: only
   the user's stable object id and sign-in name go into a server-side session. No access or refresh
   token is stored, because the page never calls Microsoft on the user's behalf. There is nothing to
   steal that we do not need.
2. **The browser holds one cookie**: `httpOnly`, `SameSite=Lax`, `Secure` over HTTPS. Sessions live in
   the gateway's memory, so a restart signs everyone out. That is fine for one user on one laptop; it
   is the first thing to change before a second gateway process exists (Phase 7).
3. **Who may sign in is an allow-list in `.env`** (sign-in names or object ids, lower-cased). An
   empty or missing list admits nobody. Entra decides who someone *is*; the list decides who may
   *use* this. A valid account off the list gets one plain 403 and nothing is stored.
4. **Every state-changing request passes two checks**: the `Origin` header must be ours, and an
   `X-CSRF-Token` header must equal the session's token (compared in constant time). A hostile page
   can neither read the token nor send our origin.
5. **The input screen is a library in the agent, run inside `chat.ask` before the graph**, not a
   graph node and not gateway code. LangGraph checkpoints a turn's input *before any node runs*, so a
   screen inside the graph would already have stored the raw question. Placing it in `ask` means the
   CLI is screened too, and no checkpoint, audit row or prompt can hold a value that was redacted.
6. **Three layers, each failing closed**, in a fixed order:
   - **PII and secrets** — Presidio with spaCy `en_core_web_md`. Emails, phone numbers, person names
     and secrets are replaced with a placeholder, and the user is told in one line what kind. Component
     names are not people: the recogniser is told the catalog's names. Secrets are redacted always.
   - **Injection** — ProtectAI's DeBERTa v3 *base* classifier, blocking at a score of 0.5 or more,
     over the *redacted* text, in pieces if the question exceeds the model's window.
   - **Topic** — a 22M-parameter MiniLM embedding compared with the menu's example questions, refusing
     below a cosine of 0.35. The pick's "anything else" stays as the second line.
   A missing or broken model closes the whole screen: every question is refused and says why.
7. **A blocked question never reaches a model, local or hosted**, and gets one plain reply at once.
   The reply travels in the `screen` event, so the page can show it.
8. **The page streams Server-Sent Events** in a fixed order (`screen`, `facts`, `summary` or `note`,
   `error`, `done`). The real turn runs in a worker thread behind one lock: the models are single
   resources and a second concurrent turn would only slow both. A per-user sliding window (10 a
   minute) and a 1,000-character cap sit in front of it, both settings with defaults.
9. **The page is Vite + React + assistant-ui, built to static files** that the gateway serves under a
   strict CSP: `default-src 'self'`, no inline script, no `eval`, no framing, `base-uri 'none'`.
   Everything shown is plain text through React's escaping; there is no `dangerouslySetInnerHTML`
   and a test plants markup in a facts table and a summary. Node is a build tool; production holds
   only the built files. No `style-src` exception for inline `style` attributes was needed.
10. **The audit row gains a `screen` column** (migration 0004): the layer names, verdicts and scores,
    and for a redaction only a count. Never a value. The trace carries the same line.
11. **The web build is a CI job named `web`**: `npm ci` from the lock file, the component tests,
    the build, `npm audit --audit-level=high`, and two Python checks that the built files hold no
    tenant id or secret and that the CSP is as written.

## Alternatives rejected

- **A plain HTML page**, which the AI recommended. Roshan chose React (SPEC-005 question 3). Cost: a
  Node build step and a job in CI; `npm audit` shows 0 vulnerabilities today. Richer views (calendar,
  release graph) are later slices of the same app.
- **A single-page app that signs in itself (MSAL.js) and calls our API with a bearer token.** Tokens
  in browser storage are readable by any script on the page, and an XSS would hand over a session.
  A server-held session with an `httpOnly` cookie has no such place to read from.
- **Keeping the Entra tokens in the session.** Nothing needs them yet. When something calls Graph or
  Azure on the user's behalf, that is a new decision with its own scopes.
- **Llama Prompt Guard 2** as the injection model. It is gated behind a Hugging Face login and
  licence, so CI would hold a secret. ProtectAI's DeBERTa is Apache-2.0 and ungated. (Its small
  variant was gated too, found on 2026-12-13, so the base one is in.) The model sits behind a small
  interface so another can replace it.
- **Putting the screen inside the graph.** It would store the raw question in a checkpoint first
  (decision 5).
- **A second service between gateway and agent.** One more thing to secure, with no benefit while
  both run in one process. The agent's database role and read-only rule are unchanged.
- **Group-based project filtering now.** One user, one company's data. It lands with Phase 3's
  approvals, where a second person first matters.
- **Presidio alone, or a paid guardrail service.** Presidio alone does not see injection; a paid
  service is a new cost line and a new party reading questions.

## Measured

On this laptop (CPU only), warm, from [Lab 04](../labs/04-web-chat-and-input-screen.md):

- **Screen p95:** PII 36 ms, injection 311 ms, topic 43 ms, **343 ms together** against a 1,500 ms
  target. Resident memory about 1,490 MB; import and load about 37 s, once, at gateway start.
- **Eval gates** (local model, no secret): injection 18 of 20 blocked and 0 of 20 benign blocked,
  PII 20 of 20 redacted, topic 20 of 20 on-topic kept and 18 of 20 off-topic refused.
- **A real turn through a real browser** took 33 to 49 s with the local model, nearly all of it the
  pick. With the pick hosted, the facts arrived in 3.9 s (29.3 s with it local), at 883 tokens in and
  85 out, $0.000131. Blocked questions answered in under a second.
- **Live:** a real Entra sign-in, an answered question whose audit row holds the user's object id and
  the verdicts, an injection refused, an off-topic refused, an email redacted, and a real signed-in
  account that was not on the allow-list got `this account is not allowed`.
- **Cost:** ₹0.

## Consequences

- **The front door is real.** `make web` serves it on `127.0.0.1:8000`. Phase 3's approvals have a
  person to attach a decision to.
- **Two injection attacks in twenty got through the classifier**, and that is by design a layer,
  not the defence: what follows is a schema-checked pick that sees no Jira text, a read-only role, and
  an output guard. English only; the classifier's project is archived and its weights are pinned.
- **Memory is the constraint.** The screen holds about 1.5 GB, the local model about the same, and
  Docker Desktop more. On a 16 GB laptop with other tools open the local model failed to load once
  ("model unavailable"), and Docker Desktop's engine went down twice. The root cause in the end was
  one unrelated background process holding 39 GB of committed memory; WSL is now capped at 3 GB as
  well (Lab 04). The gateway degrades as designed; it does not make the laptop bigger.
- **One turn at a time, one process, in-memory sessions.** Right for one user; each is a known limit
  to lift in Phase 7.
- **`web` is not yet a required check** in `.github/rulesets/main.json`. Adding it is a change to
  the live ruleset and waits for Roshan's go.
- **Contracts:** K1 (`audit_event.screen`), K3 (the Entra, web and screen names) and K9 (29 make
  targets) move to ARCH-2.3 with ACR-006. K2 is unchanged: the agent role gains nothing.
- **SPEC-006** (ServiceNow read, Foundry IQ) is next; Phase 2 closes after it.
