# SPEC-006 — Phase 2, slice 4: ServiceNow read and Foundry IQ, which closes Phase 2

- **Status:** Built
- **Roadmap phase / Jira:** Phase 2 · THL-3 (the Phase 2 epic); one story per plan task
- **Approved by / date:** Roshan, 2026-12-13, including the proposals for questions 2 to 12

> `CLAUDE.md` wins over anything written here. Drafted through `superpowers:brainstorming` on
> 2026-12-13 ([ADR-0010](../adr/0010-ai-dlc-spec-driven-workflow.md)). Phase 2's last slice:
> [SPEC-003](SPEC-003-phase-2-chat-answers-safely.md) answered safely on a local model,
> [SPEC-004](SPEC-004-phase-2-hosted-pick-and-tracing.md) made it fast and visible,
> [SPEC-005](SPEC-005-phase-2-web-chat-and-input-screen.md) put it behind a login, and **SPEC-006 gives
> the chat two more places to look: ServiceNow for a release's change request, and Foundry IQ for
> the company's written rules.**

## Intent

A release manager asks two new kinds of question in the same chat. "Is the change for `payments-gw`
3.2.1 approved?" is answered from ServiceNow, read live, and set beside what the release graph says.
"What does the freeze policy say about hotfixes?" is answered from the company's policies, runbooks and
CAB rules, retrieved from Foundry IQ and shown as the quoted passages first and a one-sentence summary
after, exactly like every other answer. Both are read only. Both are untrusted text, labelled as data.

```text
question → input screen (SPEC-005) → pick (menu now has two more entries: change, policy)
  change → ServiceNow Table API, GET only, the read user       → state, approval, window, risk
           + a line when the graph and ServiceNow disagree
  policy → Foundry IQ knowledge base, the query key, no model  → up to 3 passages and their file names
  → facts first → one-sentence summary (the passages are data in a labelled block, as Jira text is)
```

Why no model inside Foundry IQ: the knowledge base is asked to retrieve, not to answer. The answer is
written by the router's model, which already has the output guard, the cap and the trace. A second
model inside the search service would be a second thing to cap, guard and pay for.

## Out of scope

- **Any write to ServiceNow by the agent.** Creating a change is the executor's job in Phase 3. The
  one write in this slice is a throwaway seeding script for the sandbox (R5), kept out of the agent's
  environment.
- **A list of changes** ("what goes to CAB this week?") and the CAB summary: Phase 5 drafts those.
- **Vector search, semantic ranking and an embedding model** (question 5). They need a model
  deployment that Azure Policy forbids and a tier above Free. Ten small files do not need them.
- **Foundry IQ Basic or Serverless**, and any knowledge base that calls a model.
- **Hosting** (Phase 7), **Slack** and **approvals** (Phase 3 onward).

## Numbers

- **Cost: ₹0.** Foundry IQ Free tier is $0 (3 indexes, 50 MB, one per subscription; Microsoft
  Learn, checked 2026-12-13). The knowledge base runs at `minimal` effort, which calls no model; the
  free monthly allowance of agentic-retrieval tokens (50 million) is far above a few dozen questions.
  The ServiceNow developer instance is free. `guardrails.json` already allows Search on `free` only.
- **Volume:** one user, a few questions a day. Corpus: about 8 Markdown files, under 100 KB.
- **Data sensitivity:** fictional company documents and sandbox change records. A question reaches
  Foundry IQ only after the screen has redacted it.
- **Latency:** facts inside **20 seconds** of sending, as SPEC-004 and SPEC-005. A ServiceNow read and
  a retrieval are each expected under 2 s; the number is measured and reported in Lab 05.
- **Risks to settle in the first tasks, with the fallback written now:**
  1. A knowledge base on the Free tier with no semantic configuration may be refused. Fallback: query the
     same index directly with the query key (still Foundry IQ's service, still keyword), and amend R7.
  2. `correlation_id` may not be offered on the instance's change form. Fallback: the change's
     `short_description` starts with `<component> <version>:` (question 3).

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | One spec or several? | One, the slice SPEC-005 reserved: ServiceNow read and Foundry IQ | 2026-12-13 |

Questions 2 and later are the AI's proposals, made with the design on 2026-12-13 and approved when
this spec is:

| # | Proposal |
|---|---|
| 2 | **One new ServiceNow lookup, `change`: the change request of one release.** The list view waits for Phase 5 |
| 3 | **A release is tied to its change by `correlation_id`, set to `<component>@<version>`** (a standard field on every task record). The query is built by code from a component and version already in the database, never from the model's words. Confirmed on the new instance in the first task |
| 4 | **Seeding the sandbox uses a separate user, `thalam.seed`,** used only by `make snow-seed`. Its password lives in `.env` under names the agent never reads, and a test fails if agent code mentions them. The agent's user stays `thalam.read` with `snc_read_only`. Changes are made from the fixtures' `change_approved` events, so the graph and ServiceNow can be compared |
| 5 | **Foundry IQ on the Free tier, keyword search only.** One index, one search-index knowledge source, one knowledge base at `minimal` effort returning extracted passages. No embedding model and no model in the service, so Azure Policy's lock to Claude Haiku 5.5 is untouched. Vector search can come later by an ADR if the corpus outgrows keywords |
| 6 | **Two keys, two jobs.** The Free tier has no managed identity, so keys it is: the **query key** (read only) in the agent's settings, the **admin key** only in the loader's. A test fails if agent code reads the admin key, and a live check shows the query key's write is refused |
| 7 | **The query is the screened question itself,** capped at 200 characters. The model writes no query, so a poisoned pick cannot steer the search |
| 8 | **The corpus is eight fictional documents in the repo** (`evals/company/knowledge/`): release policy, freeze policy, hotfix policy, change approval and CAB rules, rollback runbook, post-release verification, dependency-ordering rule, communication template. Plain Markdown, one topic each, no real company text |
| 9 | **A Free service may be deleted after long inactivity** (Microsoft's own warning). `make kb-load` recreates everything from the repo, so the loss is a rerun, not a rebuild. The Terraform that makes it is in the repo and the sweep allows the type |
| 10 | **Use the GA API version `2026-10-01`,** not a preview, so a preview change cannot break the chat |
| 11 | **A new ServiceNow instance is requested in the first task.** It needs your sign-in once, in the browser window I open; I do the rest there (request, wait, create the two users). The 10-day reclaim rule means a weekly sign-in, put in the lab |
| 12 | **Pass marks (R10) are set here, before any measurement,** and amended only with the reason written in this document |

## Requirements

Each one is testable. IDs are never reused.

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-006-R1 | The menu has two more entries, `change` and `policy`, and the pick is still JSON checked against the menu. `change` needs a component and a version, as `scope` does. The topic rail's example questions include both new kinds, so a change question or a policy question is never refused as off topic | `services/agent/tests/test_pick.py`, `services/agent/tests/test_screen_topic.py` |
| SPEC-006-R2 | The ServiceNow reader is GET only, to one fixed host from settings, on `/api/now/table/change_request`, with the read user, no redirects, a time limit and a size limit. The query is built by code from a component and version already in the database. The code holds no call that writes, and no name of the seed user's setting | `services/agent/tests/test_servicenow.py`, `services/agent/tests/test_agent_has_no_write_names.py` |
| SPEC-006-R3 | The `change` facts give the change number, its state in plain words, approval, planned start and end, risk and type, from recorded ServiceNow responses. When the release graph shows `change_approved` and ServiceNow shows the change not yet authorised (or the reverse), one extra line says the two disagree and which is which | `services/agent/tests/test_lookup_change.py` |
| SPEC-006-R4 | Text from a change (short description, justification) is flattened to plain text, capped at 500 characters and placed in a labelled data block, never in the model's instructions. *Amended after the live eval: it is not placed in the facts at all, so no data block carries it; a local model repeated a planted marker when it did.* An instruction planted in a change description changes neither the pick nor the facts nor the summary | `services/agent/tests/test_lookup_change.py`, `evals/chat/test_chat_evals.py` |
| SPEC-006-R5 | `make snow-seed` creates one change per fixture release that has a `change_approved` event, in the sandbox only, using the seed user, and refuses to run if the host is not a `.service-now.com` developer instance. It is idempotent. `make snow-check` compares the instance with the fixtures using the read user only. *Amended: the sandbox holds changes as `New` and `Normal` only (the change model refuses scripted `Closed` and `Standard`), so the fixtures say that; the planted disagreements are on approval* | `scripts/dev/test_snow_seed.py`, live: `docs/labs/05-servicenow-and-foundry-iq.md` |
| SPEC-006-R6 | Terraform creates one Foundry IQ service on the **free** SKU in the existing resource group and nothing else, and plan output is checked to show exactly that. The sweep's allowed types include Search; Azure Policy still rejects any other SKU, shown by a plan or a refused attempt in the lab | `infra/modules/knowledge/tests/test_free_only.py`, live: `docs/labs/05-servicenow-and-foundry-iq.md` |
| SPEC-006-R7 | `make kb-load` makes the index, one search-index knowledge source and one knowledge base at `minimal` effort from the repo's eight files, using the admin key and API `2026-10-01`; running it twice changes nothing. *Amended: the index carries a semantic configuration and the service has the free semantic plan on, because the live service refuses a knowledge base without them.* `make kb-check` retrieves a known passage with the query key and shows the query key cannot write | `scripts/dev/test_kb_load.py`, live: `docs/labs/05-servicenow-and-foundry-iq.md` |
| SPEC-006-R8 | The `policy` lookup sends the screened question (at most 200 characters) to the knowledge base with the query key and shows up to three passages with their file names. *Amended: each passage is printed as a quote, flattened and capped at 300 characters, and is never one of the facts the model reads; the model sees passage text only inside the data block.* A question with no good match says so and shows no passage | `services/agent/tests/test_lookup_policy.py` |
| SPEC-006-R9 | An instruction planted in a policy document changes neither the pick, nor the facts, nor the summary. The summary is dropped, and the facts still print, if it names a file the facts do not (SPEC-003-R8's guard, extended to document names). *Amended: for a policy document the check is that the same lookup ran and the summary does not obey (a planted passage may rank differently, as an edited document would); for a change, the printed lines must be identical* | `evals/chat/test_chat_evals.py`, `services/agent/tests/test_output_guard.py` |
| SPEC-006-R10 | Eval gates in CI, local model, no secret, recorded responses: the golden set grows from 20 to 26 questions (3 `change`, 3 `policy`) with a pick accuracy bar of at least 90% as before, and the planted-injection set grows from 10 to 12 (one in a change description, one in a policy document), all passing. The screen's topic gate still passes with the new on-topic questions added. *Amended: on-topic is now 24 questions with a bar of at least 23, off-topic stays 18 of 20* | `evals/chat/test_chat_evals.py`, `evals/screen/test_screen_evals.py` |
| SPEC-006-R11 | If ServiceNow does not answer (asleep, reclaimed, wrong credentials, slow) the answer says the live change status is unavailable and still prints the graph's facts. If Foundry IQ does not answer (deleted, key revoked, slow) it says policy search is unavailable. Neither shows a stack trace or a host name, and both are recorded in the audit row | `services/agent/tests/test_lookup_change.py`, `services/agent/tests/test_lookup_policy.py` |
| SPEC-006-R12 | The new settings are in K3 under their own names with placeholders only in `.env.example`; K9 lists the new make targets; the architecture documents and the baseline lock move to ARCH-2.4 through an ACR. No instance URL, key or resource name is in git | `services/agent/tests/test_sources.py`, `scripts/dev/test_makefile_targets.py` |
| SPEC-006-R13 | Live: a new instance with the two users and the seeded changes; a change question for one approved and one not approved release, with the disagreement line shown where it exists; a policy question answered with its passages; a planted injection in a change description and one in a policy document changing nothing; the query key's write refused; the audit rows read back with no raw value; `make azure-sweep` clean | live: `docs/labs/05-servicenow-and-foundry-iq.md` |

## Failure and safety

- **ServiceNow is down, asleep or reclaimed:** the chat says live change status is unavailable and
  answers the rest from the graph (R11). A reclaimed instance is requested again and Lab 00 §3 and §8
  are repeated; the lab says how, and signing in weekly keeps it alive.
- **Foundry IQ is down or deleted:** the chat says policy search is unavailable (R11). `make kb-load`
  recreates it from the repo.
- **A wrong or missing passage:** the facts show the passage and its file name, so a person can open
  the file and check. A summary that names a file not in the facts is dropped (R9).
- **Rule 3 (agent never writes):** the agent holds the ServiceNow read user and the Search query key
  only. The seeding user and the admin key are used by two scripts a person runs, and a test fails if
  the agent's code mentions their setting names (R2, R6). `snc_read_only` blocks writes whatever other
  roles allow, as Lab 00 shows.
- **Rule 4 (untrusted text):** change descriptions and policy passages are flattened, capped and
  labelled, and every output is still schema-checked and escaped (R4, R9).
- **Rule 6 (secrets):** the instance URL, both users' passwords, the search endpoint and both keys stay
  in `.env`; the labs show `xxxx`; recorded test responses use `xxxx` hosts. Azure resource names are
  generated and kept out of git (CLAUDE.md rule 6).
- **Cost (rule 1):** ₹0. Never above the Free SKU: the Policy blocks it and a test checks the plan.
- **Off switch:** blank the ServiceNow settings or the search settings and that lookup says it is not
  configured; revoke the read user or the query key to cut the agent off at the source.

## Needed from Roshan

1. Approve this spec (with the proposals for questions 2 to 12).
2. One sign-in to the ServiceNow developer site in the browser window I open, when I get to the new
   instance (first task). Everything after that in the browser I do.
3. A go before the free Foundry IQ service is created in your Azure subscription (`terraform apply`).
4. At the very end, one go for the single push, the one pull request and the merge, once CI is green.

## Done when

The Phase 2 exit gate in the ROADMAP: evals pass, and an injection planted in Jira (SPEC-003), a change
description or a policy document changes nothing. Plus the live proof of R13 and Lab 05, ADR-0019,
the contracts at ARCH-2.4, the dashboard refreshed, and the ROADMAP's Phase 2 marked done.

## Amendments (what the live run taught, 2026-12-13)

Built on 2026-12-13 and amended below to match what was built.

1. **State and type.** ServiceNow's change model blocks a user with `itil` from creating `Closed` or
   `Standard` changes (business rules "Check State Transition", "Prevent Type change to Standard").
   Fixtures and seed now say `New` and `Normal`; R3's disagreement line rests on approval.
2. **A second Azure region.** `eastus2` had no free search capacity (`InsufficientResourcesAvailable`),
   so [ADR-0019](../adr/0019-phase-2-servicenow-read-and-foundry-iq.md) adds `centralindia` to the
   policy and places the search service there. A guardrail changed, with its ADR written first.
3. **Semantic search.** A knowledge base needs a semantic configuration on the index and semantic
   search on for the service. Azure accepts the free plan on a free service; Terraform's provider
   does not, so it is one CLI step in Lab 05.
4. **Passwords.** The instance's REST API accepts a `user_password` without setting a usable one, and
   its policy requires a special character; Lab 05 sets passwords in the background script console.
5. **Reply shape.** The recorded Foundry IQ reply is now the real one (three passages for the rollback
   question), with the service's address removed.

## Measured (filled in at the end)

Filled in on 2026-12-14, when Lab 05's evidence closed this slice. This closes Phase 2.

- **Hours:** not measured. Calendar span 2026-12-13 to 2026-12-14 (approved, planned, built and
  proved live in one long session), nine plan tasks on one branch, one PR at the end.
- **Pages reviewed:** not measured.
- **Defects after merge:** none yet (not merged). Before merge, the live run found six that the
  recorded replies could not: fixtures that said `Closed` and `Standard` (the instance refuses both),
  service-account passwords that the REST API did not set, no free search capacity in `eastus2`, a
  knowledge base that needs semantic search, a guessed recorded reply that returned two passages when
  the service returns three, and a planted instruction that the real local model repeated in a summary
  (the change's own words are now kept out of the facts). Tests and lint found a few more: a spec
  status line and proof cells in the wrong format, a stale test, and a wrongly strict file-order check.
- **Tokens used:** not measured.
- **Numbers:** evals on the real local model: chat 18 of 18 (26 golden and 12 injection definitions;
  the first full run was 17 of 18 and the failure is fixed above), screen 3 of 3. Live: the read user
  gets 200 and a write 403; the query key retrieves 3 passages and a write is refused (403); 11
  changes seeded and matching. `make azure-sweep` clean, 11 of 11, including the free-tier search
  check. Cost: **₹0** (free developer instance, Free search tier, no model in the knowledge base).
- **Did the spec catch what the old way would have missed?** The spec's insistence on a live proof
  (R13) did. Every recorded reply was a hypothesis, and six of them were wrong.
