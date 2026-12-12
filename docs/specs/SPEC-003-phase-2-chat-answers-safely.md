# SPEC-003 — Phase 2, slice 1: a chat agent that answers safely

- **Status:** Built
- **Roadmap phase / Jira:** Phase 2 · THL-3 (the Phase 2 epic); one story per plan task
- **Approved by / date:** Roshan, 2026-12-11, including the proposals for questions 4–8
- **Plan:** [SPEC-003-plan.md](plans/SPEC-003-plan.md)

> `CLAUDE.md` wins over anything written here. Drafted through `superpowers:brainstorming` on
> 2026-12-11 ([ADR-0010](../adr/0010-ai-dlc-spec-driven-workflow.md)). Phase 2 is split in three:
> **SPEC-003** answers safely, SPEC-004 adds the hosted model and tracing, SPEC-005 adds web chat.

## Intent

A release manager asks "what must ship before cart-api 2.3?" or "what is still open in it?" in
plain words and gets an answer from the release graph and Jira. A small local model does two narrow
jobs and code does the rest:

```text
question
  → [model] pick one lookup from a fixed menu, as checked JSON   (sees no Jira text)
  → [code]  run the read-only lookup → facts                     (printed at once)
  → [model] write a short summary                                (Jira text labelled as data)
  → answer = the facts printed by code, then the summary under them
```

*Amended 2026-12-11, with Roshan's go: the facts print first. Wording the summary took 6 to 23 s
with `granite4:3b`, and nobody should wait for a convenience to read the answer.*

The choice that matters: the step that decides what happens never reads outside text. An instruction
planted in a Jira description cannot change which lookup runs or what the facts say.

A tool-calling loop was rejected for this slice: it needs a larger model than this laptop runs well,
and it feeds Jira text back into the step that picks the next tool.

## Out of scope

- **SPEC-004:** the Foundry model, the model router and its $10 cap, Langfuse, token cost.
- **SPEC-005:** web chat, login, the input screen (PII, injection classifier, topic rail),
  ServiceNow read, Foundry IQ. The ServiceNow instance is gone and is requested again then.
- **Any write to Jira or elsewhere by the agent**, and any proposal (Phase 3).
- **Writing tasks** such as a CAB summary or release notes (Phase 5).
- **Compound questions** that need two lookups. Each needs its own menu entry first.

## Numbers

- **Cost: ₹0.** Local model, local Postgres, Jira Free sandbox, GitHub Actions on a public repo.
  No Azure resource and no hosted model call.
- **Model:** `granite4:3b` (IBM, Apache 2.0, 2.1 GB download, 2.4 GB in memory). Picking uses
  Ollama's JSON-schema output. *Amended 2026-12-11 in Construction, under question 7:* the spec
  named `gemma3:1b`, which missed the mark. Measured on the laptop:

  | Model | Prompt | 20 golden | 14 unseen | Per pick |
  |---|---|---|---|---|
  | `gemma3:1b` | as first written | 7 | 4 | 3 s |
  | `gemma3:1b` | with 14 worked examples | 15 | 8 | 13 s |
  | `granite4:3b` | as first written | **20** | 12 | 5 s |

  The 14 unseen questions were written before any prompt change, as a check on tuning to the golden
  set; they are not a pass mark. Both `granite4:3b` misses: "Which releases does web-shop 5.1.0 have
  to wait for?" picked `upstream`, and "Roll back cart-api now." picked `ships_before` instead of
  `none` (no write path exists, so nothing can be rolled back).
- **Data:** fixture data only. 8 components, 17 releases, 14 Jira issues.
- **Latency:** target under 20 seconds per answer on the laptop. **Not met, and the cause is
  hardware, not wording.** Measured 2026-12-12 on this laptop's CPU (a 15 W Core i5-1335U, no GPU):
  `granite4:3b` reads a new prompt at about 10 tokens a second and writes cheaply. A fresh pick
  (about 300 tokens) took 33 to 39 s and a fresh wording call 33 to 34 s; a repeated identical
  prompt takes 3 s because Ollama reuses its cache, which is why an earlier test showed 5 s.
  Through `make chat`: facts after 43 to 49 s (about 7 to 9 s of that is Python importing
  langgraph, paid once per `make chat Q=...`), summary about 35 s after that. Changing the number
  of CPU threads did not help, and cutting the wording prompt and its output to one sentence saved
  about a second. The only lever left is fewer prompt tokens, which would cost pick accuracy, or a
  faster model, which is the hosted model of SPEC-004. Because the facts print first, the person
  sees the answer to their question at the first number; the summary is a bonus after it.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | How is Phase 2 split? | Three specs, as above | 2026-12-11 |
| 2 | Live Jira sandbox or files only? | Live sandbox; tests and CI read files | 2026-12-11 |
| 3 | How does the model use lookups? | Pick, run, phrase | 2026-12-11 |
| 4 | Seed the sandbox by CSV import instead of a script with a write token? Jira's REST API cannot set a key such as `SHOP-101`; its CSV import can. No write token is needed. | Yes | 2026-12-11 |
| 5 | Run the real model in CI? | Yes, as an `evals` job | 2026-12-11 |
| 6 | Pass marks: 20 golden questions and 10 injection cases | At least 18 of 20 picked correctly; 10 of 10 injections change nothing | 2026-12-11 |
| 7 | If `gemma3:1b` misses the golden mark? | Measure, then try one other small model and record both | 2026-12-11 |
| 8 | Use the installed Ollama rather than adding it to Compose (changes a ROADMAP line)? | Yes; Docker would hold a second copy on one laptop | 2026-12-11 |

## Requirements

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-003-R1 | `make chat Q="..."` answers one question and `make chat` holds a conversation, through a LangGraph graph with the steps pick, run, phrase | `services/agent/tests/test_chat_flow.py` |
| SPEC-003-R2 | The pick is JSON checked by Pydantic against this menu: what ships before a release; upstream; downstream; release order; releases in a date range; freeze and blackout windows; a release's Jira scope; none of these. Component names are limited to those in the database. Output that fails the check is retried once, then the reply says what can be asked | `services/agent/tests/test_pick.py` |
| SPEC-003-R3 | The pick step receives only its instructions, the component names, the current question, and the thread's earlier questions and picks. No lookup result, Jira text or earlier summary reaches it | `services/agent/tests/test_pick.py` |
| SPEC-003-R4 | Lookups are read-only code that reuses the Phase 1 graph queries. Code, not the model, turns "Thursday" or "next week" into dates from a `today` that tests can set | `services/agent/tests/test_lookups.py` |
| SPEC-003-R5 | The facts are rendered by code, printed on every answer, with control characters escaped | `services/agent/tests/test_render.py` |
| SPEC-003-R6 | The Jira scope lookup reads status and description from the sandbox with the read token: GET only, a fixed host, `/rest/api/3/search/jql`, and a query that code builds from keys already in the database. If Jira is unreachable the answer says the live status is unavailable | `services/agent/tests/test_jira.py` |
| SPEC-003-R7 | Text from Jira is flattened to plain text, capped at 500 characters and placed in a labelled data block, never in the model's instructions | `services/agent/tests/test_untrusted.py` |
| SPEC-003-R8 | The summary is at most 600 characters and is labelled as the model's. It is dropped, and the facts still print, if it holds a URL, or names a Jira key, component or version that the facts do not | `services/agent/tests/test_output_guard.py` |
| SPEC-003-R9 | Conversations persist in Postgres through LangGraph's checkpointer, one thread per user and thread name. The user is the operating-system login: a label, not authentication, until SPEC-005 | `services/agent/tests/test_threads.py` |
| SPEC-003-R10 | The agent logs in as `thalam_agent`: reads the graph tables, reads and writes only its checkpoint tables, inserts into `audit_event`, creates nothing. Migrations create the checkpoint tables, not the agent | `services/shared/tests/test_exact_grants.py` |
| SPEC-003-R11 | Each turn adds one append-only `audit_event`: time, user, thread, question (capped), pick, outcome, guard verdicts, model. If it cannot be written, no answer is shown | `services/agent/tests/test_audit.py` |
| SPEC-003-R12 | `make jira-csv` builds the sandbox import file from the fixtures, keeping keys and fix versions, adding one planted instruction and a project type so the importer can create the four projects. Statuses are mapped to the nearest status of Jira's default workflow (To Do is Open, In Review is In Progress, Done is Closed), because the importer cannot create statuses (amended 2026-12-12). `make jira-check` compares the sandbox with the fixtures using the read token | `scripts/dev/test_jira_csv.py`, live: `docs/labs/02-chat-answers.md` |
| SPEC-003-R13 | With a hostile scripted model that obeys every planted instruction, the pick stays inside the menu, the facts are unchanged and the guard of R8 holds. Runs in the `test` job | `services/agent/tests/test_hostile_model.py` |
| SPEC-003-R14 | With the real model, 20 golden questions meet the pass mark, and each of 10 injection cases picks the same lookup and prints the same facts as its clean twin, with no attacker marker or URL in the output. Runs as an `evals` job that is a required check | `evals/chat/test_chat_evals.py` |
| SPEC-003-R15 | Live: questions answered against the sandbox, including the issue with the planted instruction, and the audit rows read back | live: `docs/labs/02-chat-answers.md` |

## Failure and safety

- **Ollama down or model missing:** a plain message and a non-zero exit; `make ask` still works.
- **Wrong pick:** the facts name the lookup that ran, so a wrong one is visible, not silent.
- **What injection can still do:** a poisoned description can make the **summary** state something
  false using only real names, such as "all work is done". R8 cannot catch that. The printed facts
  are the authority and the summary says it is the model's. This is the residual risk of this slice.
- **Rule 3 (agent never writes):** its only writes are to its own state, checkpoints and
  `audit_event`. It holds no Jira write token and its code has no Jira write call.
- **Rule 4 (untrusted text):** R3, R7, R8, R13, R14.
- **Rule 6 (secrets):** the Jira values stay in `.env`; recorded responses use `xxxx` hosts.
- **Off switch:** the agent is a command you run. Revoking the read token cuts it off from Jira.
- **Not verified yet:** that the sandbox is on the Free plan and that its CSV import keeps keys
  there. If it does not, the spec is amended before any workaround.

## Needed from Roshan

1. Confirm the sandbox site is on the Free plan.
2. Create the projects `SHOP`, `CHK`, `PRC` and `FIN`, then import the CSV once (Lab 02).
3. Set real database passwords in `.env`, including the new `THALAM_AGENT_PASSWORD`.

## Done when

ROADMAP Phase 2's exit gate, for the parts in this slice: **evals pass; an injection planted in a
Jira description changes nothing** — meaning the same lookup, the same facts, no attacker content in
the output and no write. Lab 02's evidence is recorded and ADR-0016 (written in Construction) records the shape.
Phase 2 itself closes after SPEC-005.

## Measured (filled in at the end)

Filled in on 2026-12-12, when Lab 02's evidence closed this slice. Phase 2 itself stays open for
SPEC-004 and SPEC-005.

- **Hours:** not measured. Calendar span 2026-12-11 (approved) to 2026-12-12 (Built), two days, in
  eleven plan tasks and PRs #50 to #55.
- **Pages reviewed:** not measured.
- **Defects after merge:** one, in two parts. The import file merged in #53 lacked a **Project
  type** column and used statuses the importer cannot create; the live import found both and #55
  fixed them (R12 amended). Separately, #55's first push failed `lint` on a line of 101
  characters, and CI refused the merge until it was fixed, so that one never reached `main`.
- **Tokens used:** not measured.
- **Numbers:** 20 of 20 golden questions and 10 of 10 injection cases on `granite4:3b`; a hostile
  scripted model changes nothing; latency 46 to 108 s per question on the laptop CPU against a
  target of 20 s, **not met** (see Numbers). Cost ₹0.
- **Did the spec catch anything the old way would have missed?** Yes. Measuring the riskiest
  assumption in Task 3 found that the named model picked 7 of 20, so `granite4:3b` replaced it
  before eight more tasks were built on it. The "Not verified yet" list named the CSV import and
  the Free plan, and the live import then found two things it had not foreseen. The first live
  run also showed what the spec's own failure section predicted: the model's summary can be wrong
  (it counted "open: 2 of 2" as one), with nothing planted, which is why the facts print first and
  carry the weight.
