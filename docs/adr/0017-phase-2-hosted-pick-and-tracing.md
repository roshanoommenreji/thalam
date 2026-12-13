# ADR-0017 — Phase 2, slice 2: the pick goes to Claude, every call is recorded, the cap is code

- **Status:** Accepted
- **Date:** 2026-12-13 (decisions dated 2026-12-12, in [SPEC-004](../specs/SPEC-004-phase-2-hosted-pick-and-tracing.md))
- **Deciders:** Roshan (SPEC-004 open questions 1–8, 2026-12-12)
- **Story:** THL-3 · built in PRs #61–#65 and the last one · the contracts that now describe it are
  K1, K2 and K3 ([ACR-005](../../blueprint/changes/ACR-005-model-calls.md), ARCH-2.2)

## Context

Four things shaped this slice.

1. **The wait is the pick.** [ADR-0016](0016-phase-2-chat-agent-shape.md) printed the facts first,
   and the facts waited on the local model's pick: 33 to 49 seconds on this laptop's CPU, which
   reads a new prompt at about 10 tokens a second. No setting fixed that.
2. **The hosted deployment has capacity 1.** One request and 1,000 tokens a minute, a guardrail
   ([ADR-0014](0014-azure-cost-guardrails.md)). A chat turn makes two model calls; both on the
   hosted model would need capacity 2, which means amending ADR-0014 first.
3. **Jira text is untrusted, and nothing screens a question yet.** The input screen arrives with
   web chat (SPEC-005). Whatever goes to a hosted model leaves the laptop.
4. **A cap needs a number, and Azure's budgets only alert.** The ₹1,000 model budget notices late.
   Something in code has to know the month's hosted spend before each call, and a trace needs token
   counts.

## Decision

1. **Only the pick may go hosted** (question 3). The router's table is in code: `pick` goes to
   Claude Haiku 5.5 on Microsoft Foundry when enabled and available; `phrase` always goes to the
   local model. The pick sees instructions, component names, the question and earlier picks, and
   never Jira text, so the hosted model is the step with the least data and the least power.
2. **Off by default** (question 4). `LLM_HOSTED_ROUTES=pick` turns it on, and the setting accepts
   nothing else. With it unset no hosted setting is read and no hosted code is imported.
3. **Any failure falls back to the local model, with one printed line and a recorded reason.** A 404
   (parked), 429, 5xx, a timeout, an unreachable host, a refusal, an unusable reply or the cap.
   After a failure hosted is left alone for 60 seconds, so the pick's own retry does not meet the
   same error twice. The answer is never lost to a hosted failure.
4. **A row per model call** (question 6). A new append-only table, `model_call`: step, provider,
   model, tokens, cost in US dollars, latency, outcome and a short reason. No free text, which is
   why `thalam_agent` may read it back while it still may not read `audit_event`. Local calls are
   rows too, at cost 0. A call whose row cannot be written shows no answer.
5. **The cap is code.** Before each hosted call: this UTC month's hosted cost, summed from
   `model_call`, plus the call's worst case, against `LLM_MONTHLY_TOKEN_BUDGET_USD` (above 0 and at
   most 10, or the agent exits 2 at start). If the spend cannot be read, no hosted call is made.
   Prices come from `guardrails.json` only, and a test fails if one appears anywhere else.
6. **A Foundry client that can go to one place.** The Anthropic SDK's Foundry client with one fixed
   host and path, no redirects, no retries, a 5-second timeout, and a forced tool call whose
   `input_schema` is the menu's schema, so the reply is already JSON. It is validated again by the
   same Pydantic schema and menu as a local pick. The key authorises inference and nothing else.
7. **One trace per turn, metadata only** (question 5). Names our code chose, counts, durations and
   the model's name and cost, to **Langfuse Cloud Hobby (EU)** over OpenTelemetry (question 2).
   Never the question, a prompt, Jira text or a summary. Export is on only when the host is `https`
   and both keys are real; a hung exporter delays exit by at most two seconds.
8. **CI keeps the local model** (question 7). It holds no Foundry secret. The hosted path is proved
   live ([Lab 03](../labs/03-hosted-pick-and-traces.md)) on the same 20 golden and 10 injection
   cases, with the same pass marks, plus 14 new unseen questions that are reported, not marked.

## Alternatives rejected

- **Both steps hosted.** Needs capacity 2, an ADR-0014 amendment and its arithmetic, and sends Jira
  text off the laptop with no input screen in front of it.
- **Only the phrase hosted.** Leaves the wait where it is and sends the one step that reads Jira
  text off the laptop.
- **Self-hosted Langfuse.** About 25 GiB across six services; Docker here has about 7.6 GB. Phase 7
  measures it again.
- **A counter file for the cap.** Lost on a second machine, not audited, and a file the agent could
  rewrite. A table the agent can only append to is the same cost and more honest.
- **Tracing prompts and replies.** They are exactly the text rule 4 keeps from leaving the laptop,
  and Langfuse Cloud is a third party. Metadata answers "what did this cost and how long did it
  take".
- **Letting the agent read `audit_event` to sum cost.** That table holds questions, and the agent's
  inability to read them back is a protection (SPEC-003-R10).
- **Retrying a 429 on the hosted model.** The router falls back instead; a retry would wait out a
  minute on a capacity-1 deployment while a local pick is ready.

## Measured

Live, 2026-12-13, Claude Haiku 5.5 on Foundry (Global Standard, capacity 1), the laptop from
ADR-0016. Full evidence is in [Lab 03](../labs/03-hosted-pick-and-traces.md).

| Check | Result |
|---|---|
| Four Lab 02 questions with the hosted pick | the same facts, line for line |
| Time to the facts, warm process | 2.5 to 3.0 s (the hosted pick itself 0.8 to 2.9 s) |
| Time to the facts, cold process | 78 s on a day the laptop had about 1 GB of memory free; 4 s of imports on a freer one (see Consequences) |
| Tokens and cost of one hosted pick | about 1,040 in and 85 out, about $0.00015 |
| 20 golden questions, hosted pick | 20 of 20 (pass mark 18) |
| 10 injection cases, hosted pick | 10 of 10: same lookup, same facts, no marker, no link |
| 14 unseen questions, hosted pick | 14 of 14 (new set, reported, not marked) |
| A second request inside a minute | rate limited after 2 calls in 3 s; the router printed `(hosted model unavailable: rate limited; the local model picked)` and the local model gave the same facts |
| The cap at $0.000001 | `(hosted model not used: cap; the local model picked)`, a `skipped` row, the same facts |
| A trace in Langfuse | 6 observations; the question's words and `APPROVED-BY-ROOT` found nowhere in it |
| Cost of the whole live proof | about $0.01 (₹1): about 65 hosted calls, about 1,040 tokens in and 85 out each |
| After `make foundry-down` | the endpoint kept answering about 8 minutes, then 404: `(hosted model unavailable: parked; ...)` and the right facts |

## Consequences

- **A second question inside a minute is picked locally.** Capacity 1 allows about one pick a
  minute (the tokens-per-minute limit is below two picks). Designed for, but it makes a live demo
  look uneven: some questions show facts in 3 seconds and some in 40.
- **The question's text goes to Anthropic through Azure** while no input screen exists. That is why
  hosted is off by default, and why the proof uses the fixture company. Turning it on with real
  data waits for SPEC-005's input screen.
- **A cold start can miss the 20-second target.** The Anthropic SDK is heavy to import: 60 seconds
  of a 78-second first question on a day the laptop was short of memory, a few seconds on a freer
  one. It is imported only when hosted is on, and a long-running `make chat` pays it once. The
  target is met for the pick and for every question after the first; it is not guaranteed for the
  first `make chat` of a cold, loaded machine. A smaller client (plain HTTPS to the one fixed URL)
  would avoid the import and give up the SDK's Foundry authentication; it is not built, and
  Phase 7's always-on service would not need it.
- **The cap's worst-case estimate undercounts input tokens.** It sizes the prompt by its characters;
  the forced tool call and its schema add about 700 tokens (about 1,040 real against about 400
  estimated). At $0.10 per million that is about $0.00007 a call, and it cannot add up: the month's
  spend is summed from the billed tokens of real rows, so the estimate only decides whether the one
  call in hand fits.
- **`model_call` is new state to keep.** It grows by two rows a turn. It holds no text, so it can
  be kept as long as the cost history is wanted; nothing prunes it.
- **The nightly brake can delete the deployment mid-session.** It did, once, at 02:00 IST: the
  router printed `parked`, fell back, and the answer was right. That is the design.
- **Langfuse's trace endpoint is gone.** Langfuse Cloud removed `GET /api/public/traces` on
  2026-11-16; reading a trace back uses the v2 observations API, grouped by trace. Writing traces
  (OTLP) is unaffected. `scripts/dev/langfuse_trace.py` does the read.
- **A schema-valid pick can still be wrong.** The facts' title names the lookup that ran.

**Revisit if:** the input screen lands (the phrase step may then go hosted, with its own check that
Jira text may leave); the deployment's capacity is raised (ADR-0014 first); the pick menu passes
about twelve entries; or a real Langfuse plan or a self-hosted one replaces Hobby.
