# SPEC-005 — Phase 2, slice 3: a web chat behind a login, with an input screen

- **Status:** Built
- **Roadmap phase / Jira:** Phase 2 · THL-3 (the Phase 2 epic); one story per plan task
- **Approved by / date:** Roshan, 2026-12-13, including the proposals for questions 9 to 12

> `CLAUDE.md` wins over anything written here. Drafted through `superpowers:brainstorming` on
> 2026-12-13 ([ADR-0010](../adr/0010-ai-dlc-spec-driven-workflow.md)). Phase 2 now runs in four slices:
> [SPEC-003](SPEC-003-phase-2-chat-answers-safely.md) answered safely on a local model,
> [SPEC-004](SPEC-004-phase-2-hosted-pick-and-tracing.md) made it fast and visible, **SPEC-005 puts
> it behind a login on a web page and screens what people type**, SPEC-006 adds the knowledge sources
> (ServiceNow read, Foundry IQ). The roadmap's old SPEC-005 held all five; it was too big to review.

## Intent

A release manager opens a web page, signs in with their company account, asks a release question and
sees the facts first, then a one-sentence summary, exactly as `make chat` does today. Before any model
sees the question, an input screen redacts personal data and secrets, refuses injection attempts and
refuses questions that are not about releases ([ADR-0005](../adr/0005-layered-guardrails.md) layers 1
to 3). The user is a real, signed-in identity, not the operating-system login of SPEC-003.

```text
browser (React page, static files) ──session cookie──▶ gateway (FastAPI, services/gateway)
  gateway:  Entra ID sign-in (OIDC code flow + PKCE), allow-list, size cap, rate limit
  → input screen (thalam_agent.screen, called by chat.ask):  PII and secrets redacted → injection check → topic rail
  → the existing chat graph, in-process:  pick → run → phrase      (role thalam_agent, read-only)
  → Server-Sent Events:  screen verdicts → facts table → summary → done
  a blocked question gets one plain reply and no model call, local or hosted
```

Why in-process: the gateway imports the agent as a library. A second service between them would be
one more thing to secure, and the agent's database role and read-only rule stay exactly as they are.
Why a server-held session: the gateway does the sign-in and keeps the tokens itself, so the browser
holds only an `httpOnly` cookie and no token ever sits where page script can read it.

## Out of scope

- **SPEC-006:** ServiceNow read (the instance is gone and is requested again then) and Foundry IQ.
- **Group filtering** ("a user only sees projects their groups allow", ADR-0005 layer 1, second
  half). One user and one company's data today; it lands with Phase 3's approvals, where a second
  person first matters.
- **Slack**, approvals and any write by the agent (Phase 3 onward).
- **Hosted on by default.** The switch stays `LLM_HOSTED_ROUTES=pick`, off unless set (SPEC-004-R8).
  A hosted *summary* needs capacity 2 on the deployment, a guardrail change that needs ADR-0014
  amended first.
- **The calendar and release-graph views.** The page shows a facts table and text. Richer views are
  later slices of the same React app.
- **Deploying the gateway** to Azure (Phase 7). It runs on the laptop, `make web`.
- **Fine-tuning the classifier**, and any paid guardrail service.

## Numbers

- **Cost:** ₹0. An Entra app registration is free and adds no Azure resource, so
  `guardrails.json` and the budgets are untouched. The screen's models run on the laptop's CPU.
- **Users and volume:** one real user today. Limits are per user: at most 1,000 characters a question
  and 10 questions a minute (R5). The hosted cap of SPEC-004 still applies unchanged.
- **Data sensitivity:** questions and fixture data only. Raw PII is never stored: the audit row and
  traces keep counts and verdict names, never the value (R6, R9).
- **Latency:** the facts inside **20 seconds** of sending, as SPEC-004, with hosted pick on or off
  the same bar. The screen's p95 per layer is **measured and reported** against a target of 1.5 s
  for all three together on warm models (ADR-0005 asked for the p95 per layer). Models load once at
  gateway start, never per question: Lab 03 showed a cold Python import costing 60 s on this laptop.
- **Memory and size:** the classifier (184M parameters), the embedding model (22M) and the
  spaCy name model together measured 1,490 MB resident on this laptop, warm, with torch on the CPU
  (bar: 1,500 MB), and 37 s to import and load (bar: 45 s); first-ever import 63 s. Torch stays;
  onnxruntime is not needed yet. Weights on disk: about 0.83 GB.
- **Models:** classifier `protectai/deberta-v3-base-prompt-injection-v2` (Apache-2.0, not gated; the small variant turned out to be gated, so Roshan chose base on 2026-12-13,
  English only, project archived, weights fixed), behind a small interface so Llama Prompt Guard 2
  can replace it. Embedding model: a 22M-parameter sentence encoder, Apache-2.0 and not gated; the
  exact one is confirmed in the plan. Both were checked on 2026-12-13; neither needs a token, so CI
  holds no new secret.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | One spec or several? The roadmap's SPEC-005 held five pieces. | Two: this one (gateway, login, page, input screen) and SPEC-006 (ServiceNow read, Foundry IQ) | 2026-12-13 |
| 2 | How do people log in? | Microsoft Entra ID, OIDC, against the tenant that already holds the Azure subscription. Tests use a fake issuer; the code holds no login bypass | 2026-12-13 |
| 3 | What is the page built with? ADR-0007 left it to a spike. | Vite + React + assistant-ui (`LocalRuntime` streaming from our own endpoint), built to static files that the gateway serves. Roshan chose React over the plain-HTML option I recommended; Node is a build tool only | 2026-12-13 |
| 4 | Which injection classifier? | ProtectAI DeBERTa, ungated so CI needs no token (the base variant: the small one needed a Hugging Face login, found 2026-12-13). Llama Prompt Guard 2 is gated behind a Hugging Face login and licence | 2026-12-13 |
| 5 | What happens to PII and secrets? | Redact, tell the user in one line, carry on. Secrets are always redacted. Only counts are stored | 2026-12-13 |
| 6 | Is the topic rail a separate check? | Yes: embedding similarity before any model call; the pick's "anything else" stays as the second line | 2026-12-13 |
| 7 | Hosted default once the screen exists? | Still off; one setting turns it on | 2026-12-13 |
| 8 | Group-based project filtering now? | No: login now, groups with Phase 3 | 2026-12-13 |

Questions 9 and later are the AI's proposals, made with the design on 2026-12-13 and approved when
this spec is:

| # | Proposal |
|---|---|
| 9 | The gateway keeps tokens server-side and sets one `httpOnly`, `SameSite=Lax` session cookie (`Secure` over HTTPS). Every state-changing request also needs an origin check and a header token, so a hostile page cannot post a question as the user |
| 10 | Who may sign in is an allow-list of Entra accounts in `.env`. An empty list admits nobody |
| 11 | The input screen lives in `thalam_agent.screen` and runs in `chat.ask`, before the graph, so `make chat` is screened as well as the web page and a raw question never reaches a checkpoint (amended 2026-12-13 during planning: LangGraph stores a turn's input before any node runs). The CLI loads the models on start |
| 12 | Pass marks (R13) are set here, before any measurement, and amended only with the reason written in this document |

## Requirements

Each one is testable. IDs are never reused.

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-005-R1 | `GET /login` starts an OIDC authorisation-code flow with PKCE, a random `state` and a `nonce`. The callback accepts a code only for a `state` the gateway issued, and an ID token only if its signature, issuer, audience, `nonce` and expiry check out. Tokens stay on the server; the browser gets one `httpOnly`, `SameSite=Lax` cookie. `POST /logout` ends the session. An expired or unknown cookie is a 401 | `services/gateway/tests/test_login.py` |
| SPEC-005-R2 | Only an account on the allow-list gets a session; any other valid Entra account gets a plain 403 and nothing is stored. An empty or missing allow-list admits nobody | `services/gateway/tests/test_allowlist.py` |
| SPEC-005-R3 | Every route except `/login`, the callback, `/healthz` and the static page needs a session. Every state-changing route also rejects a wrong `Origin` and a missing header token | `services/gateway/tests/test_session_guard.py` |
| SPEC-005-R4 | The signed-in user's stable Entra object id is the thread's user (amending SPEC-003-R9) and is written to the audit row and to the trace. Two users never see each other's threads | `services/gateway/tests/test_gateway_threads.py` |
| SPEC-005-R5 | A question over 1,000 characters, or a user's 11th question in a minute, gets a plain reply and no model call. The limits are settings, in code with defaults, not hard-wired in handlers | `services/gateway/tests/test_limits.py` |
| SPEC-005-R6 | The screen redacts email addresses, phone numbers, person names and secrets (keys, tokens, passwords) with Presidio before anything else reads the question. The reply says in one line what kind was redacted. The audit row and trace hold the kinds and counts and never the value. Secrets are redacted whatever else is in the question | `services/agent/tests/test_screen_pii.py` |
| SPEC-005-R7 | The injection check scores the redacted question and blocks at or above its threshold with a plain reply and no model call. Questions longer than the model's window are scanned in pieces, and any piece can block | `services/agent/tests/test_screen_injection.py` |
| SPEC-005-R8 | The topic rail compares the question's embedding to the menu's example questions and refuses below its threshold with a plain reply and no model call. The pick's "anything else" stays as the second line | `services/agent/tests/test_screen_topic.py` |
| SPEC-005-R9 | The screen fails closed. If a screen model is missing or fails to load, the question is refused with a plain message and no model runs. Each layer's verdict (name, pass or block, a score, milliseconds) goes to the audit row (migration 0004 adds `audit_event.screen`) and the trace, with no question text | `services/agent/tests/test_screen_fail_closed.py` |
| SPEC-005-R10 | The screen runs in `chat.ask`, before the graph, so `make chat` and the gateway share it and no checkpoint, audit row or prompt holds a redacted value. A scripted model that counts its calls sees none for a blocked question | `services/agent/tests/test_screen_in_graph.py` |
| SPEC-005-R11 | `POST /api/ask` streams Server-Sent Events in a fixed order: `screen`, `facts`, `summary`, `done`. A block ends after `screen`. Facts are sent before the model phrases anything. Every text value is escaped by code, and an error ends the stream with a plain `error` event | `services/gateway/tests/test_stream.py` |
| SPEC-005-R12 | The page is static files served by the gateway with a strict CSP (`default-src 'self'`, no inline script, no `eval`). No component renders model or Jira text as HTML. A component test feeds the page a facts table and a summary holding markup and a planted marker, and none runs or shows as HTML | `services/gateway/tests/test_csp.py`, `web/src/__tests__/render.test.tsx` |
| SPEC-005-R13 | Eval gates in CI, local model, no secret: **injection**: 20 attacks, at least 18 blocked, and 20 benign release questions, at most 1 blocked. **PII**: 20 cases, all redacted, no raw value in any stored row. **Topic**: 20 on-topic and 20 off-topic questions, at least 19 and 18 right. The 20 golden questions and 10 planted-injection cases of SPEC-003-R14 still pass | `evals/screen/test_screen_evals.py` |
| SPEC-005-R14 | The p95 time of each screen layer on warm models is measured over the eval questions and reported in Lab 04 against the 1.5 s target. The screen's models load once, at gateway start | `scripts/dev/test_screen_timing.py`, live: Lab 04 |
| SPEC-005-R15 | The web build is reproducible and gated: `package-lock.json` committed, `npm ci`, `tsc`, component tests, and `npm audit` failing CI on a high or critical finding. No secret, tenant id or client id is in the built files or in git | `scripts/dev/test_web_build.py`, `web/src/__tests__/adapter.test.ts`, and the CI job named web |
| SPEC-005-R16 | Live: sign in through Entra in a real browser; ask four questions (two answered, one with a pasted fake email, one off-topic) and one planted injection; the audit rows read back with the user id and verdicts and no raw value; a second Entra account off the allow-list is refused; hosted pick on for one question and off for another; the deployment parked and `make azure-sweep` clean if it was raised | live: `docs/labs/04-web-chat-and-input-screen.md` |

## Failure and safety

- **The gateway is down:** no web chat; `make chat` still works on its own. **A screen model will not
  load:** every question is refused with that reason (R9), never passed through unscreened.
- **Entra is unreachable:** no new sign-ins. Existing sessions keep working until they expire.
- **A wrong screen verdict:** a benign question blocked is visible and the user can rephrase; an
  attack let through still meets the schema-checked pick, the read-only agent and the output guard.
  The classifier is one layer, not the defence; the eval gates measure how often each side is wrong.
- **What leaves the laptop:** nothing new. Only a redacted question can go hosted, and only with
  `LLM_HOSTED_ROUTES=pick`.
- **Rule 3 (agent never writes):** the gateway adds no write path and no new database grant beyond
  what R4 and R9 need on existing tables; the plan confirms whether a migration is needed at all.
- **Rule 4 (untrusted text):** chat input is now treated as untrusted at the door (R6 to R8) and
  every value shown is escaped (R11, R12).
- **Rule 6 (secrets):** the Entra tenant id, client id and client secret and the allow-list stay in
  `.env`; labs show `xxxx`. The page's built files hold none of them.
- **Cost (rule 1):** ₹0 new spend.
- **Off switch:** stop the gateway (`make web` ends), or empty the allow-list to admit nobody.

## Needed from Roshan

1. A go before the app registration is created in your Entra tenant (it is a change to your
   directory, free), or do it yourself in the portal from the lab's steps. Then put the tenant id,
   client id, client secret and your account in `.env`.
2. Two Entra accounts for the live proof: yours, and a second one that is **not** on the allow-list.
   A guest or test user in the same tenant is enough.
3. A go before the model weights are downloaded from Hugging Face (about 0.83 GB), and a go before
   `make foundry-up` if the hosted half of R16 is run.

## Done when

ROADMAP Phase 2's lines for this slice: real identity, and the input screen (guardrails v1, the
rest). Plus: the live proof of Lab 04 recorded, the screen's eval gates green in CI, and the facts
inside 20 s through the browser. Phase 2 itself closes after SPEC-006.

## Measured (filled in at the end)

Filled in on 2026-12-13, when Lab 04's evidence closed this slice. Phase 2 itself stays open for
SPEC-006.

- **Hours:** not measured. Calendar span 2026-12-13 (approved, planned and built the same day), in
  twelve plan tasks on one branch, one PR at the end.
- **Pages reviewed:** not measured.
- **Defects after merge:** none yet (not merged). Before merge, a person using the real page found
  one the tests had not (a blocked question left the page waiting for ever), and the tests, `make lint`
  and the full run found seven more: a fixtures file that mypy saw twice, two test
  files with the same name, a `Depends` default that ruff refused, two mypy errors, a spec proof cell
  that the coverage script read as a file path, and two eval modules that each loaded the screen.
- **Tokens used:** not measured.
- **Numbers:** screen p95 warm: PII 36 ms, injection 311 ms, topic 43 ms, 343 ms together against a
  target of 1,500 ms (**met**). Memory about 1,490 MB (bar 1,500), load 37 s (bar 45). Gates:
  injection 18 of 20 blocked and 0 of 20 benign blocked (**met**: at least 18 and at most 1), PII
  20 of 20, topic 20 of 20 on-topic and 18 of 20 off-topic (**met**). The facts inside 20 s through the
  gateway: **met with the pick hosted** (3.9 s; one hosted pick was 883 tokens in, 85 out, $0.000131)
  and **not met with the local model** (29 to 49 s, nearly all the pick), as SPEC-004 already
  measured. Blocked questions answer at once. Cost: ₹0 of Azure spend, and under ₹1 of tokens
  (the month's hosted total is $0.0017).
- **Did the spec catch anything the old way would have missed?** Yes, three things. Writing the
  numbers first (the 1.5 GB bar and the 45 s load) is what made the screen load once at start, which
  is also what kept it inside the memory the laptop has. Planning found that LangGraph stores a turn's
  input before any node runs, so the screen had to move out of the graph into `chat.ask` and the spec
  was amended (proposal 11) before any code stored a raw question. And listing "a second account that
  is not on the allow-list" as a need meant the 403 was proved against real Entra, not only a fake
  issuer. What it got wrong: it named a gated model (the small injection classifier), found when
  the download was tried, and it expected "facts first" to mean seconds, which depends on the pick.
