# SPEC-004 — Phase 2, slice 2: a hosted pick, a cost cap in code, and traces

- **Status:** Built
- **Roadmap phase / Jira:** Phase 2 · THL-3 (the Phase 2 epic); one story per plan task
- **Approved by / date:** Roshan, 2026-12-12, including the proposals for questions 4–8

> `CLAUDE.md` wins over anything written here. Drafted through `superpowers:brainstorming` on
> 2026-12-12 ([ADR-0010](../adr/0010-ai-dlc-spec-driven-workflow.md)). Phase 2 is split in three:
> [SPEC-003](SPEC-003-phase-2-chat-answers-safely.md) answered safely on a local model, **SPEC-004
> makes the wait for an answer short and every model call visible**, SPEC-005 adds web chat.

## Intent

A release manager asks a question and sees the facts in seconds, not after 45 s of a laptop CPU
reading a prompt. The router ([ADR-0006](../adr/0006-model-provider-and-routing.md)) sends the
**pick** step, and only that, to Claude Haiku 5.5 on Microsoft Foundry
([ADR-0012](../adr/0012-microsoft-foundry-and-azure.md)). The **phrase** step stays on the local
model. Every model call, local or hosted, is recorded with its tokens and cost, the month's hosted
spend is capped in code, and each turn is traced to Langfuse
([ADR-0004](../adr/0004-llm-observability-otel-and-langfuse.md)).

```text
question
  → [router → Claude on Foundry]  pick one lookup          (sees the question and component names,
                                                            never Jira text; ~330 tokens)
  → [code]  run the lookup → facts                          (printed at once, a few seconds in)
  → [router → local granite4:3b]  one-sentence summary      (Jira text stays on the laptop)
  every call: one model_call row (tokens, USD) and one trace span, with no Jira text in either
  hosted unavailable, parked, rate-limited or over the cap → the local model picks, and a line says so
```

Why this split, and not the other two: facts print first, so the pick is the step a person waits
for (33 s fresh on this CPU) and the phrase is a bonus after it. The pick is also the step that
needs the least data, which is the rule a large organisation's model gateway follows: send each
call the minimum that lets it do its job, and keep untrusted text away from the step that decides
what happens. Sending both steps would need capacity 2 on the deployment, which changes a guardrail
number and needs ADR-0014 amended first; sending only the phrase would leave the wait where it is
and send Jira text off the laptop.

## Out of scope

- **SPEC-005:** web chat, login, the input screen (PII, injection classifier, topic rail),
  ServiceNow read, Foundry IQ. Until then a question typed by the operator goes to the hosted model
  as it is, which is why hosted is off by default (R8).
- **The phrase step on the hosted model.** It becomes a one-line change in the router's table once
  the input screen exists, and needs its own check that Jira text is allowed to leave.
- **Raising the deployment's capacity or the cap of 3.** Both are guardrails (ADR-0014).
- **Self-hosting Langfuse.** It needs about 25 GiB across six services; Docker here has about
  7.6 GB. Phase 7 measures it again.
- **Prompt management, datasets and scores in Langfuse**, and alerts on its data.
- **Any write by the agent.** The Foundry key can run inference and nothing else.

## Numbers

- **Cost:** ₹0 to build and test: tests use a scripted hosted client and no network. The live proof
  makes about 60 calls of about 330 tokens, roughly 20,000 tokens. At the price in
  `guardrails.json` ($0.10 per million input, $0.50 per million output, checked 2026-11-22 and
  **re-checked on the day it goes live**) that is well under ₹10, against the model's ₹1,000
  budget and the router's $10 cap. Langfuse Cloud Hobby is free: 50,000 units a month, 30 days of
  data, 2 users, no card (checked 2026-12-12). A turn is about 6 units, so about 8,000 turns.
- **Capacity:** the deployment stays at capacity 1: 1 request and 1,000 tokens a minute. One request
  per question fits it; a second question inside the same minute gets a 429 and is picked locally.
- **Latency target:** the facts within **20 seconds** of pressing Enter through `make chat`. About
  8 s of that is Python importing langgraph, and a hosted pick is 1 to 3 s. The summary arrives
  about 35 s after the facts, as today. SPEC-003's 20 s target was for the whole answer and was
  not met; this one is for the part that matters.
- **Data leaving the laptop:** to Foundry, the question and the component names. To Langfuse, call
  metadata only (R10). Fixture data only today.
- **Model:** Claude Haiku 5.5, Global Standard, parked by default; the local model stays
  `granite4:3b`.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Hosted model and tracing in one spec, or apart? | One spec, tracing built first, so the cost record exists before any money is spent | 2026-12-12 |
| 2 | Where do traces go? Self-hosted Langfuse does not fit this laptop. | Langfuse Cloud Hobby (free). Export is off when its keys are absent | 2026-12-12 |
| 3 | Which step goes to the hosted model? | The pick only, "what would a big IT organisation do": minimum data, untrusted text away from the deciding step, local as the fallback | 2026-12-12 |
| 4 | Hosted on or off by default? | Off. It turns on only with `LLM_HOSTED_ROUTES=pick`, so nothing leaves the laptop by accident while no input screen exists | 2026-12-12 |
| 5 | What may a trace carry? | Metadata only: tokens, cost, latency, lookup, verdict, lengths. No question text, no Jira text, no summary body | 2026-12-12 |
| 6 | How does the cap know the month's spend? | From a new append-only `model_call` table; `thalam_agent` gets `SELECT` on it (a K2 change, ACR-005) | 2026-12-12 |
| 7 | Do the CI evals use the hosted model? | No: CI holds no secret. The hosted path is proved live (Lab 03) on the same 20 golden and 14 unseen questions, with the same pass marks | 2026-12-12 |
| 8 | When is the spend go? | `make foundry-up` only for the live proof, on Roshan's go, then `make foundry-down` and `make azure-sweep` | 2026-12-12 |

Questions 4 to 8 are proposals made with the design on 2026-12-12 and approved with it ("write the
spec"); Roshan re-confirmed them when he approved this document on the same day.

## Requirements

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-004-R1 | Migration 0003 adds `model_call`: `id`, `at`, `thread`, `purpose` (`pick` or `phrase`), `provider` (`local` or `hosted`), `model`, `tokens_in`, `tokens_out`, `cost_usd`, `latency_ms`, `outcome` (`ok`, `failed` or `skipped`), `detail` (a short reason from our own vocabulary, such as `parked` or `cap`). It holds no free text. `thalam_agent` may `INSERT` and `SELECT` on it and nothing else there; no role may `UPDATE` or `DELETE` | `services/shared/tests/test_exact_grants.py` |
| SPEC-004-R2 | Every model call writes exactly one `model_call` row, local or hosted, including a call that failed and one that fell back. A local call's cost is 0. If a row cannot be written, no answer is shown (as SPEC-003-R11 does for audit rows) | `services/agent/tests/test_model_calls.py` |
| SPEC-004-R3 | A hosted call's cost is its tokens times the price in `guardrails.json`; no code repeats a price. A test fails if a price appears anywhere else | `scripts/dev/test_budget_wiring.py`, `services/agent/tests/test_cost.py` |
| SPEC-004-R4 | The router's table is in code: `pick` goes to hosted when enabled and available, `phrase` always goes local. A scripted hosted client receives the pick and never the phrase | `services/agent/tests/test_router.py` |
| SPEC-004-R5 | The hosted pick falls back to the local model on 404 (parked), 429, 5xx, a timeout, a missing setting, an unusable reply, or the cap. The answer is never lost to a hosted failure. One plain line says it fell back and why, and the row records the reason in `detail` | `services/agent/tests/test_router.py` |
| SPEC-004-R6 | The cap: with this UTC month's hosted cost at or above `LLM_MONTHLY_TOKEN_BUDGET_USD`, or if it cannot be read, no hosted call is made. The check runs before the call, on a worst-case estimate. A value above 10, or not a number, stops the agent at start with a plain message | `services/agent/tests/test_cap.py` |
| SPEC-004-R7 | The Foundry client calls one fixed host and one path (`/anthropic/v1/messages`), follows no redirect, reads its key and resource name from `.env`, and prints neither. Its reply is validated by the same schema and menu as a local pick (SPEC-003-R2), retried once, then refused | `services/agent/tests/test_hosted.py` |
| SPEC-004-R8 | With `LLM_HOSTED_ROUTES` unset, no hosted call is made, no Foundry setting is needed, and behaviour is SPEC-003's | `services/agent/tests/test_router.py` |
| SPEC-004-R9 | Each turn is one OpenTelemetry trace with a span for pick, run and phrase, and a GenAI-convention span (`gen_ai.*` attributes: system, model, token counts) for each model call, carrying the cost | `services/agent/tests/test_tracing.py` |
| SPEC-004-R10 | No span holds the question, any Jira text, a prompt or a summary body. A planted marker in Jira text, in the question and in a hostile model's reply is found in no exported span | `services/agent/tests/test_tracing.py` |
| SPEC-004-R11 | Export goes to Langfuse over OTLP/HTTP only when its keys are set. An exporter that fails or hangs never fails an answer or delays it by more than 2 seconds at exit | `services/agent/tests/test_tracing.py` |
| SPEC-004-R12 | A hostile scripted hosted client (prose, an off-menu pick, an obeying reply, a request for a write) changes nothing: the pick stays inside the menu, no lookup runs outside it, and the guard of SPEC-003-R8 still holds. The prompt it receives never holds a planted Jira marker | `services/agent/tests/test_hostile_hosted.py` |
| SPEC-004-R13 | Live: with the deployment up, the hosted pick scores at least 18 of 20 golden questions and the 10 injection cases change nothing; the 14 unseen questions are reported, not marked. The local CI evals are unchanged | live: `docs/labs/03-hosted-pick-and-traces.md` |
| SPEC-004-R14 | Live: four questions through `make chat` with the facts inside 20 s; `model_call` rows with real tokens and cost; a trace seen in Langfuse with no free text; a cap set to near zero forces the local fallback and its line; then the deployment parked and `make azure-sweep` clean | live: `docs/labs/03-hosted-pick-and-traces.md` |

## Failure and safety

- **Hosted down, parked, rate-limited or over the cap:** the local model picks and one line says
  so. This is the normal state whenever the deployment is parked, which is by default.
- **Langfuse down or its keys missing:** nothing happens; no export is attempted, or a failed one is
  dropped. An answer never waits on a trace for more than 2 seconds.
- **The row cannot be written:** no answer, as with audit rows. The cap depends on that row.
- **A wrong hosted pick:** the facts name the lookup that ran, so it is visible. A schema-valid pick
  can still be wrong; the live golden run measures how often.
- **What leaves the laptop:** to Foundry, the operator's question and the component names, with no
  PII screen until SPEC-005. That is why hosted is off by default and the proof uses fixture data. To
  Langfuse, metadata only.
- **Rule 3 (agent never writes):** the Foundry key authorises inference only. The agent's grants
  gain one `SELECT`, on a table of numbers.
- **Rule 4 (untrusted text):** Jira text goes to the local phrase step alone (R4, R12), and to no
  trace (R10).
- **Rule 6 (secrets):** the Foundry resource name and key, and the Langfuse host and keys, stay in
  `.env`; the lab shows `xxxx`. A Foundry resource name is an address.
- **Cost (rule 1):** the cap is in code at $10, below the ₹1,000 model budget, which is below the
  brake. The deployment is parked unless the live proof needs it.
- **Off switch:** unset `LLM_HOSTED_ROUTES`, or `make foundry-down`, or the nightly brake at 02:00.

## Needed from Roshan

1. Sign up for Langfuse Cloud Hobby (EU region), make a project, and put `LANGFUSE_HOST`,
   `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` in `.env`.
2. Confirm `.env` holds the real Foundry names from Lab 00 (`ANTHROPIC_FOUNDRY_RESOURCE`,
   `ANTHROPIC_FOUNDRY_API_KEY`, `LLM_HOSTED_MODEL`) and set `LLM_MONTHLY_TOKEN_BUDGET_USD` (at most
   10).
3. A go before `make foundry-up` for the live proof, and again before the lab's last step.

## Done when

ROADMAP Phase 2's remaining lines for this slice: the model router with its cap in code, tracing,
token cost per conversation recorded. Plus: the live proof of Lab 03 recorded, the hosted pick
meeting the same pass marks as the local one, and the facts inside 20 s. Phase 2 itself closes
after SPEC-005.

## Measured (filled in at the end)

Filled in on 2026-12-13, when Lab 03's evidence closed this slice. Phase 2 itself stays open for
SPEC-005.

- **Hours:** not measured. Calendar span 2026-12-12 (approved) to 2026-12-13 (Built), in eight plan
  tasks over PRs #61 to #65 and one last PR for the live proof and the documents. After Roshan asked
  on 2026-12-12 for fewer push-and-merge cycles, Tasks 5 to 7 went as one PR and Task 8 as the last.
- **Pages reviewed:** not measured.
- **Defects after merge:** none found. CI was green on every PR before it merged. Before merge the
  tests and `make lint` caught four things in the code (a hosted failure that was not recorded as a
  failed row, an over-long docstring, a SQLAlchemy type that mypy refused, and a test helper
  imported across test files), all fixed in the same task.
- **Tokens used:** not measured.
- **Numbers:** hosted pick 20 of 20 golden, 10 of 10 injection, 14 of 14 on fourteen new unseen
  questions; the facts in 2.5 to 3.0 s once the process is warm (the pick itself 0.8 to 5.1 s),
  against a 20 s target, **met warm and not met cold** (78 s on a loaded laptop, 60 s of it the
  SDK's import). One hosted pick is about 1,040 tokens in and 85 out, about $0.00015. The proof's
  whole hosted spend was about $0.01 (₹1), against the model's ₹1,000 budget.
- **Did the spec catch anything the old way would have missed?** Yes, four things, and one it got
  wrong. The "Not verified yet" thinking found the Foundry client's SDK (`httpx2`) and the forced
  tool call before any code was written, and splitting the build so tracing and the cost record
  came before any spend meant the proof could read its own bill. The live proof then found what
  no test could: a hosted pick costs three times the tokens the spec assumed (the forced tool's
  schema), so one pick fills the deployment's minute; the SDK's import makes a cold first question
  slow; Langfuse Cloud had removed the endpoint the plan used to read a trace back (replaced by
  v2 observations); and a deleted deployment keeps answering for several minutes. The nightly
  brake also deleted the deployment in the middle of the proof, which showed the fallback working
  in earnest.
