# SPEC-007 — Phase 3, slice 1: proposals, policy and the executor

- **Status:** Built
- **Roadmap phase / Jira:** Phase 3 · THL-4 (the Phase 3 epic); one story per plan task
- **Approved by / date:** Roshan, 2026-12-14, as drafted: the split, questions 2 to 12 and the two new database roles

> `CLAUDE.md` wins over anything written here. Drafted through `superpowers:brainstorming` on
> 2026-12-14 ([ADR-0010](../adr/0010-ai-dlc-spec-driven-workflow.md)). Phase 3 is the first time Thalam
> **changes** anything, so it is cut the way Phase 2 was. **SPEC-007 (this one)** is the safe core: a
> proposal, a policy check, a person's decision, and an executor that does two things in the sandboxes.
> **SPEC-008** (next) puts the decision in Slack, with reminders, escalation and the graph's
> `interrupt()` and resume. The Phase 3 exit gate is met after SPEC-008.

## Intent

A release manager says, in the chat, "create the release records for `payments-gw` 3.3.0". Today the
agent can only read, so it answers that it cannot. After this slice it **files a proposal**: one row
that says "create the Jira version and the ServiceNow change for this release", checked against a
written policy, and waits. A person approves or denies it from the terminal. A separate **executor**
process, the only thing holding write credentials, does exactly what was approved, once, and records
what happened. The agent never writes to Jira or ServiceNow ([CLAUDE.md rule 3](../../CLAUDE.md)); its
only write is the proposal row.

```text
chat: "create the release records for payments-gw 3.3.0"
  → input screen (SPEC-005) → pick: propose_release (component, version)         [model picks only]
  → agent (role: INSERT on proposal only)
       builds the proposal IN CODE from the validated component and version, checks policy (OPA):
       ask → row "pending" · never → row "refused" with the reason · same release already open → says so
  → chat answers: "proposal 12 filed, waiting for approval. Nothing has been created."

make proposals          → lists open proposals           make decide 12 approve|deny
  → decision row (who, when, reason)

make executor           → (role: executor; the only holder of write credentials)
  for each approved, unexpired proposal: policy again → step 1 Jira version → step 2 ServiceNow change
  → execution row per step, outcome row at the end; a repeat run finds both done and changes nothing
```

One approval covers one proposal, and a proposal has two ordered steps, so a person approves "the
release records for 3.3.0" once, not twice. Each step is policy-checked and executed on its own.

## Out of scope

- **Slack** (the approval card, reminders, escalation, announcements) and **`interrupt()` with resume**:
  SPEC-008. Here a person decides in the terminal, and the chat does not wait for the outcome.
- **Any other action**: closing a change, releasing a Jira version, rollback, calendar or Confluence
  writes. They arrive with the phase that needs them (Phases 4 to 6). Only the policy's `never` rule
  for a successful close is written now, as policy plus a test, because it must exist before the action.
- **`auto` actions.** Everything starts `ask` ([CLAUDE.md](../../CLAUDE.md), Kaval ADR-0017). No action
  earns `auto` in this slice, and the policy has no way to give one.
- **A web approval page.** Slack replaces it in SPEC-008; building both would be wasted work.
- **Hosting the executor** (Phase 7). It runs on the laptop, started by hand.

## Numbers

- **Cost: ₹0.** The Jira and ServiceNow sandboxes are free, OPA is an open-source binary run in
  process, and nothing new is created in Azure, so `guardrails.json` and the budgets are untouched. The
  model is used exactly as before (one pick, one summary); a proposal adds no model call.
- **Volume:** one user, a handful of proposals a day. Four small tables, a few rows each.
- **Data sensitivity:** component names and version numbers only. A proposal holds no free text from a
  person, a model, Jira or ServiceNow (R9).
- **Latency:** filing a proposal is part of the usual chat turn, facts inside **20 s** as before. The
  executor finishes a proposal inside 30 s of starting; both sandboxes are expected under 2 s a call.
- **Expiry: 4 hours** from filing, from Kaval ADR-0048 (decision 3: an approval is permission for
  *now*). The number lives once, in settings, and a test checks the documents quote it.
- **Risks to settle in the first tasks, with the fallback written now:**
  1. The ServiceNow Change Management API (`/api/sn_chg_rest/change`) may refuse a user with `itil`
     on this instance. Fallback: the Table API, which SPEC-006's seeding already uses (question 8).
  2. The Jira sandbox's write token must be a **separate bot account** with only the right to create
     versions. If Atlassian cannot scope it that narrowly, say so in the lab and record what it can do.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | One spec or several for Phase 3? | Two: this one (the safe core, approved from the terminal), then SPEC-008 (Slack, expiry steps, `interrupt()`) | 2026-12-14 |

Questions 2 and later are the AI's proposals, made with the design on 2026-12-14 and approved when
this spec is:

| # | Question | Proposal |
|---|---|---|
| 2 | What does one proposal contain? | One kind, `release_records`, with two ordered steps (`jira.create_version`, `servicenow.create_change`). One approval, two idempotent steps, each recorded on its own. Rejected: two proposals per request (double the approvals) |
| 3 | How does a person decide in this slice? | `make proposals` and `make decide <id> approve\|deny`. The decision records the operating-system login, the stand-in ADR-0016 used before Entra, and a reason capped at 200 characters. SPEC-008 moves this to Slack. Rejected: a web page (Slack replaces it) |
| 4 | How is OPA run? | Embedded: the agent and the executor each run `opa eval` as a subprocess on the **same** `policy/policy.rego` (Kaval ADR-0017), with a pinned, checksum-verified binary fetched by `make opa-install` into a git-ignored folder and in CI. Rejected: an OPA server (one process, a few calls a day) |
| 5 | Which Postgres roles? | Two new: `thalam_approver` (writes `decision`) and `thalam_executor` (reads `proposal` and `decision`, writes `execution` and `outcome`). The agent role gets `INSERT` on `proposal` and nothing else new. No role can update or delete. Widening K2 is an ACR (ACR-008), approved with this spec |
| 6 | Which write credentials? | Jira: a separate bot token that Roshan creates (`JIRA_WRITE_TOKEN`). ServiceNow: `thalam.write` with role `itil`, which I create on the instance (`SERVICENOW_WRITE_*`). Both are read by the executor's code only, and a test fails if agent or gateway code names them |
| 7 | When may the executor really write? | It starts in **dry-run** (`EXECUTOR_MODE`, default `dry-run`): it records what it would do and calls nothing. `live` is set by hand, and I ask for Roshan's go before the first live write |
| 8 | Which ServiceNow API? | The Change Management API first, as the roadmap says (`POST /api/sn_chg_rest/change/normal`), with the Table API as the fallback if the instance refuses. Either way the change carries `correlation_id` = `<component>@<version>` and a fixed-template description |
| 9 | What proves creation in the sandboxes? | One new fixture release, `payments-gw@3.3.0`, in state `ready` with neither a Jira version nor a change. The sandboxes cannot delete what the executor creates, so Lab 06 says how to clean up by hand |
| 10 | What is `never` in this slice? | (a) release records for a release that falls inside a freeze or blackout window; (b) for one already `released`, `rolled_back` or `cancelled`; (c) closing a change as successful without a post-release check: a rule and a test only, since no such action exists yet. A hotfix exception is a later spec |
| 11 | What does the model see and write? | Nothing new in its input. It may pick `propose_release` with a component and version, which code checks against the same patterns as SPEC-006 (`[a-z0-9-]{1,40}`, `\d{1,9}\.\d{1,9}\.\d{1,9}`) and against the graph. It writes no word of a proposal, and the summary only describes the filing |
| 12 | What happens to an approval nobody uses? | The executor refuses one older than 4 hours since filing and records `expired`. Reminders and escalation are SPEC-008 |

## Requirements

Each one is testable. IDs are never reused.

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-007-R1 | Migration `0005` adds `proposal`, `decision`, `execution` and `outcome`, each append-only. A proposal has an id, kind, component, version, an idempotency key (`<component>@<version>`, not a unique index: see the amendments), who filed it, the policy's class and reason, a status and the time it was filed. A decision has the proposal, approve or deny, who, a capped reason and a time. An execution row is one step: the proposal, the step name, its result (`done`, `already_done`, `would_do`, `failed`) and a short detail from our own vocabulary. An outcome is the proposal's final result (`done`, `partial`, `failed`, `denied`, `expired`, `refused`) | `services/shared/tests/test_proposal_tables.py` |
| SPEC-007-R2 | Postgres grants are exact, as K2 is today: the agent may `SELECT` and `INSERT` on `proposal` (it reads proposals back to find an open duplicate) and sees nothing else new; `thalam_approver` may `SELECT` `proposal` and `outcome` and `SELECT`, `INSERT` on `decision`; `thalam_executor` may `SELECT` `proposal`, `decision` and the seven graph tables (to re-evaluate the policy) and `SELECT`, `INSERT` on `execution` and `outcome`; none may `UPDATE` or `DELETE` any of the four, and none is a superuser | `services/shared/tests/test_exact_grants.py` |
| SPEC-007-R3 | The menu gains `propose_release`. Given a component and a version that pass the patterns and exist in the graph, the agent files one `release_records` proposal built in code, and the answer says the proposal number, that it waits for approval and that nothing has been created. An open proposal for the same release is not duplicated: the answer names the existing one. The person must spell out the component and the version in the question itself; if either is missing the answer asks "Which release?" and nothing is filed | `services/agent/tests/test_propose.py` |
| SPEC-007-R4 | `policy/policy.rego` classes every step `ask` or `never`; no rule produces `auto`. `never` for a release inside a freeze or blackout window, for a state of `released`, `rolled_back` or `cancelled`, and for a successful close without a post-release check. A `never` proposal is filed as `refused` with its reason and can never be approved | `policy/policy_test.rego` run by `opa test`, `services/shared/tests/test_policy.py` |
| SPEC-007-R5 | The agent and the executor evaluate the **same** `policy/policy.rego`; a test checks there is one copy. The executor evaluates it again before every step, with the graph as it is then, so a release that entered a freeze after approval is refused | `services/executor/tests/test_policy_again.py` |
| SPEC-007-R6 | `make proposals` lists open proposals with their policy class; `make decide ID=<id> VERDICT=approve\|deny [REASON="..."]` writes a decision as `thalam_approver`. A `refused`, expired or already-decided proposal cannot be decided again; a second decision is refused, not appended | `services/shared/tests/test_decide.py` |
| SPEC-007-R7 | The executor acts only on a proposal that is `ask`, approved, unexpired and not yet executed. An approval older than 4 hours since filing (`PROPOSAL_EXPIRY_MINUTES`, default 240) is refused and recorded as `expired`; so is a proposal with no decision. Time is read from the database, not the executor's clock. A step that failed is tried again by a later pass, no sooner than 60 seconds after it failed | `services/executor/tests/test_gate.py` |
| SPEC-007-R8 | `make executor` runs once or in a loop, as `thalam_executor`, with `EXECUTOR_MODE` defaulting to `dry-run`: in dry-run it writes `would_do` rows and calls no outside API, and the proposal stays open (no outcome is written, so a later `live` pass still acts on it). Only `live` calls Jira and ServiceNow | `services/executor/tests/test_modes.py` |
| SPEC-007-R9 | The Jira step creates the version named by the release in the one sandbox project named by `JIRA_WRITE_PROJECT` with the write token (found by name first), and a version that already exists is `already_done` with no second create. The ServiceNow step creates one change with `correlation_id` `<component>@<version>` and a fixed-template description built from the validated fields, and one that already exists is `already_done`. Running the executor twice changes nothing the second time. A failure in step 2 leaves step 1's row, and a rerun finishes step 2 only | `services/executor/tests/test_jira_step.py`, `services/executor/tests/test_snow_step.py`, `services/executor/tests/test_idempotent.py` |
| SPEC-007-R10 | A denied, expired, refused or undecided proposal calls **no** outside API, shown by a fake transport that fails the test on any call. A step's failure records `failed` with a reason from our own vocabulary (`unreachable`, `unauthorized`, `rejected`, `server_error`, `bad_reply`, `not_configured`) and never a response body, an address or a token | `services/executor/tests/test_no_call.py`, `services/executor/tests/test_errors.py` |
| SPEC-007-R11 | The agent and the gateway have no write path. A test fails if their code names `JIRA_WRITE_TOKEN`, `SERVICENOW_WRITE_*`, `EXECUTOR_MODE`, or imports the executor package or a Jira or ServiceNow write call; the write hosts are checked (Jira only through `api.atlassian.com/ex/jira/<cloud id>`, ServiceNow only an https `*.service-now.com` host, no redirects) | `services/agent/tests/test_agent_has_no_write_names.py`, `services/executor/tests/test_hosts.py` |
| SPEC-007-R12 | Outside text never enters a proposal. Every field of a proposal and of the text sent to Jira and ServiceNow is built by code from the validated component, the validated version and fixed words; a planted instruction in a Jira description, a change or the chat question changes neither a proposal nor what the executor sends | `services/agent/tests/test_propose.py`, `services/executor/tests/test_templates.py`, `evals/chat/test_chat_evals.py` |
| SPEC-007-R13 | Eval gates in CI, local model, no secret: the golden set grows from 26 to 29 questions (two `propose_release`, one a `never` refusal) at the same pick bar of at least 90%, and the planted-injection set grows from 12 to 14 (a planted text in a Jira description and one in a ServiceNow change cannot file, change or approve a proposal), all passing | `evals/chat/test_chat_evals.py` |
| SPEC-007-R14 | The new settings are in K3 under their own names with placeholders only in `.env.example`; K1 lists the four tables, K2 the two roles and K9 the new make targets; the architecture documents and the baseline lock move to ARCH-2.5 through ACR-008. No instance URL, token, e-mail or resource name is in git | `services/shared/tests/test_settings_listed.py`, `scripts/dev/test_makefile_targets.py` |
| SPEC-007-R15 | Live, in the sandboxes: a proposal filed from the chat for `payments-gw@3.3.0`; the same request for a release inside a freeze refused as `never`; a denied proposal that changes nothing; an approved one run in dry-run (nothing created), then live (one Jira version and one ServiceNow change appear); a second live run that changes nothing; a four-hour-old approval refused; the agent's database role refused a write to anything but `proposal`; the audit rows and the four tables read back with no raw outside text; `make azure-sweep` clean | live: `docs/labs/06-proposals-policy-and-executor.md` |

## Amendments (what was built differs from the draft in these ways)

Recorded 2026-12-14, after Tasks 1 to 8. None widens what was approved; each is where the code was
fitted to the facts.

1. **No unique index on the idempotency key.** The draft said "unique among open proposals". "Open"
   is derived (no decision, not expired), which a unique index cannot express, and a plain unique
   index would block a second proposal once the first finished. The agent instead takes an advisory
   lock and refuses to file a second row for the same key inside the open window (R3); an index on
   (`idempotency_key`, `at`) makes the lookup cheap.
2. **The agent can read `proposal`.** The draft said "read nothing new". Finding an open duplicate
   needs a `SELECT`, so the agent holds `SELECT, INSERT` on `proposal` and still cannot see
   `decision`, `execution` or `outcome` (R2, K2).
3. **The executor reads the graph.** Re-evaluating the policy before each step (R5) needs the graph as
   it is then, so its role also holds `SELECT` on the seven graph tables (R2, K2).
4. **Outcome words.** There is no `dry_run` outcome: dry-run writes only `would_do` execution rows and
   leaves the proposal open. The outcome set is `done, partial, failed, denied, expired, refused` (R1, R8).
5. **ServiceNow is written through the Table API,** the fallback the draft named in risk 1, so the
   change is a `change_request` row with `correlation_id` `<component>@<version>` (R9).
6. **Jira is called through `api.atlassian.com/ex/jira/<cloud id>`,** as the read side already is, with
   three new settings (`JIRA_WRITE_EMAIL`, `JIRA_WRITE_PROJECT`, `JIRA_WRITE_TOKEN`) (R9, R11, K3).
7. **A failed step is retried after 60 seconds,** not "never retries": a later pass finishes the rest,
   and a rerun still changes nothing that is already done (R7, R9).
8. **A proposal needs the release spelled out.** The pick step for `propose_release` ignores the
   model's guess and the thread's memory and takes the component and version only from the question
   itself, so a proposal can never be filed for a release the person did not name (R3, R12).
9. **The web gateway stays read-only for proposals.** The gateway builds the chat without a proposal
   store, so `propose_release` there is refused with "proposals are not configured here". Filing from
   the web, and approving there, are SPEC-008's (R11).
10. **`make decide` takes `ID`, `VERDICT` and `REASON` as variables,** quoted environment variables
    like `make ask`, not positional words (R6).

## Failure and safety

This slice touches the one rule the whole design rests on: **the agent never gets write access**.

- **How the agent is kept read-only.** Its database role can `INSERT` one row type and read nothing new
  (R2); it holds no write token and its code may not name one (R11); the executor is a separate process
  with its own database role and its own credentials. A model that is fooled can, at worst, file a
  proposal for a release the person named, and a person still has to approve it.
- **Untrusted text is data.** A proposal is built from two validated fields and fixed words (R12). The
  model never writes into one, so a planted instruction in Jira, ServiceNow or the chat has nowhere to go.
- **The executor re-checks everything.** Policy again (R5), the decision, the expiry (R7), and an
  idempotency check at each outside system (R9), so a stale, repeated or half-finished run cannot do
  harm. Approval is permission for now, not for ever.
- **Down or wrong.** If the executor is not running, approved proposals wait, then expire after 4 hours
  and are refused: nothing happens late by surprise. If one step fails, the other step's result stays,
  and a rerun finishes the rest. If a sandbox is asleep or reclaimed, a step records `failed` and the
  proposal shows it; nothing retries on its own in this slice.
- **Turning it off.** `EXECUTOR_MODE` back to `dry-run`, or stop the process, or blank the write
  tokens: each stops all writes at once. The agent's `propose_release` entry is withdrawn by blanking
  the proposal database settings, like every other off switch (R3).
- **Observed.** Every proposal, decision, step and outcome is a row, and each chat turn that files one
  has its `audit_event` row as before. `make proposals` shows what is waiting, so nothing waits unseen.
- **Secrets.** The write tokens live only in `.env` and are read by the executor's code (R11, R14).

## Done when

The Phase 3 exit gate in the ROADMAP is met **in part**: a Jira version and a ServiceNow change appear
in the sandboxes after a person approves, and a denied proposal changes nothing. The Slack approval
is SPEC-008's, and Phase 3 closes after it. Plus the live proof of R15 and Lab 06, ADR-0020, the
contracts at ARCH-2.5, the dashboard refreshed and the ROADMAP's Phase 3 lines for this slice ticked.

## Needed from Roshan

1. Approve this spec, including the proposals for questions 2 to 12 and the K2 widening (ACR-008).
2. A **Jira write token** for a separate bot account that can only create versions in the sandbox
   project. I can drive the Atlassian sign-in in the Playwright window, as I did for ServiceNow, if you
   sign in there first.
3. A go before the first **live** write (`EXECUTOR_MODE=live`), and a go before each push and merge.

## Measured (filled in at the end)

Filled in on 2026-12-16, when the live proof closed this slice. Phase 3 stays open for SPEC-008.

- **Hours:** not measured. Calendar span 2026-12-14 (approved, planned, built to Task 9 in one long
  session) to 2026-12-16 (live proof), ten plan tasks on one branch, one PR at the end.
- **Pages reviewed:** not measured.
- **Defects after merge:** none yet (not merged). Before merge: the first Rego rule failed open on an
  empty input (caught by the Rego tests); the agent needed one `SELECT` on `proposal` that the draft
  forgot; the first chat answer named a `make decide` command with the wrong arguments (caught by
  running the lab); two new fixture releases moved four tests; the live run found three more that no
  recorded reply could: the write-bot check asked for a project read the scoped token does not allow, the
  new ServiceNow user form has no "web service access only" box, and a sloppy `.env` reader sent a token
  with its trailing comment and was told 401.
- **Tokens used:** not measured.
- **Numbers:** evals on the real local model: chat 20 of 20 tests (29 golden questions, 14 planted
  injections), screen 3 of 3. Live, 2026-12-16: proposal 409 approved, dry run created nothing, one live
  run created one Jira version and one ServiceNow change (`CHG0030012`), a second pass changed nothing;
  proposal 410 denied and nothing created; proposal 411 expired and could not be decided; the agent role
  refused every write by hand. `make azure-sweep` clean, 11 of 11. Cost: **₹0**.
- **The one honest caveat.** Claude clicked approve (409) and deny (410) on Roshan's explicit instruction
  while he was away, after the permission layer first blocked it. The decisions' reason text says so.
  The mechanism is proved (a different database role decides; the executor only acts on that), but it
  was not an independent human approval. SPEC-008's Slack card is where a person decides in earnest.
- **Did the spec catch what the old way would have missed?** Yes, again the live proof. Every recorded
  fake agreed with the code and three of the real systems did not.
