# Architecture overview

Updated whenever a component is added, removed or rewired (Definition of Done, item 6).

The detailed version is data: [architecture.toml](architecture.toml) holds every part with its
definition and what flows in and out, the step-by-step flows, the Azure resources and how the
brake is wired, the DevOps path and a glossary. `make dashboard` draws it. Change both files
together.

## Built today: Phase 1, the release graph

Phase 1 ([SPEC-002](../specs/SPEC-002-phase-1-release-graph.md),
[ADR-0015](../adr/0015-phase-1-shape.md)) runs on one laptop with no model and no cloud. Of the
design below, only a file-reading collector, Postgres and a read-only CLI exist. The proof to run is
[Lab 01](../labs/01-release-graph.md).

```
 evals/company/    catalog/*.yaml · releases/*.yaml · jira/*.json · calendar.yaml
        │  make load: read_company checks every file first; any problem writes nothing
        ▼
 thalam_loader ─▶ Postgres (127.0.0.1, in Docker)
                    mirrors       component · dependency · release_item · calendar_window
                    written once  release · release_need · release_event   (INSERT only)
        │  make ask: load_graph, as thalam_reader, in one REPEATABLE READ snapshot
        ▼
 Graph (immutable) ─▶ upstream · downstream · must_ship_before · release_order  (pure functions)
        ▼
 the answer: names, versions, ranges, states and dates, with an exit code; no model
```

1. **Read.** `make load` reads the company folder and checks all of it. One problem anywhere and
   nothing is written, with the file and field named.
2. **Write.** As `thalam_loader`, in one transaction. The mirror tables are made to match the
   files, and a component that leaves the catalog is retired, never deleted. Releases, needs and
   events only gain rows, and the role's grants refuse any `UPDATE` or `DELETE` on them.
3. **Ask.** `make ask Q="before cart-api 2.3"` reads every table as `thalam_reader`, which can only
   `SELECT`, and builds one `Graph`. `must_ship_before` follows each release's needs upstream
   first, skips what prod already satisfies and reports what nothing can satisfy.

Phase 1 calls no model. Phase 2's first slice adds one, below, its second makes the pick fast, and its third adds a login and an input screen.

## Built today: Phase 2, slice 1, a chat agent that answers safely

[SPEC-003](../specs/SPEC-003-phase-2-chat-answers-safely.md) and
[ADR-0016](../adr/0016-phase-2-chat-agent-shape.md): `make chat` answers a release question in
plain words, on a small local model, and cannot be steered by what Jira says. The proof to run is
[Lab 02](../labs/02-chat-answers.md).

```
 question ─▶ flatten, cap
    ▼
 PICK    model (Ollama, granite4:3b): one entry of a fixed menu, as JSON a Pydantic schema checks
         sees: instructions, component names, the question, earlier questions and picks. No Jira text
    ▼
 RUN     read-only code: Phase 1 graph queries (as thalam_agent) · Jira read (GET, read token)
         ─▶ audit_event row written (no row, no answer) ─▶ FACTS print here
    ▼
 PHRASE  model: one sentence; Jira text only flattened, capped and labelled as data
         guard: dropped if it holds a URL or a key, component or version the facts lack
         ─▶ "Model summary: ..." under the facts
```

- **Who can do what.** `thalam_agent` reads the graph tables, appends to `audit_event`, and reads
  and writes only its own checkpoint tables (schema `agent`, one thread per user and name). It
  cannot write the graph, and there is no Jira write call in its code (rule 3).
- **What the model never does.** It never reads Jira text when it picks, and it does not decide what
  the facts say: code prints them. A poisoned description can at worst make the summary wrong, and
  the facts above it stay right.
- **What runs it.** Ollama on the laptop (not in Compose), and the Jira sandbox, seeded by a CSV
  import (`make jira-csv`, then Lab 02). CI runs the same model as the `evals` job, the sixth
  required check on `main`.

## Built today: Phase 2, slice 2, a hosted pick, a cap in code and traces

[SPEC-004](../specs/SPEC-004-phase-2-hosted-pick-and-tracing.md) and
[ADR-0017](../adr/0017-phase-2-hosted-pick-and-tracing.md): the same chat agent, with the wait
shortened and every model call visible. The proof to run is [Lab 03](../labs/03-hosted-pick-and-traces.md).

```
 question ─▶ flatten, cap
    ▼
 PICK    router ─▶ Claude Haiku 5.5 on Foundry (only if LLM_HOSTED_ROUTES=pick, the deployment is up,
                   and the month's hosted spend plus this call's worst case is under the cap)
                   else ─▶ Ollama, with one printed line saying why
         sees: instructions, component names, the question, earlier picks. Never Jira text
    ▼
 RUN     as before ─▶ audit_event row ─▶ FACTS print
    ▼
 PHRASE  always Ollama (Jira text never leaves the laptop)
 every model call: one model_call row (tokens, USD, reason) and one span, with no text in either
 one trace per turn ─▶ Langfuse Cloud Hobby (metadata only; off unless its keys are set)
```

- **The cap is code, not a hope.** Before each hosted call the router sums this UTC month's
  `cost_usd` over hosted rows and adds the call's worst case. At or over `LLM_MONTHLY_TOKEN_BUDGET_USD`
  (at most $10) it does not call. Azure's own budgets only alert, and late.
- **The deployment has capacity 1** (one request and 1,000 tokens a minute). A second question inside
  a minute gets a 429, the router picks locally and leaves the hosted model alone for 60 s.
- **Off by default.** With `LLM_HOSTED_ROUTES` unset, nothing hosted is read, built or called, and
  the agent behaves as in slice 1.

## Built today: Phase 2, slice 3, a web chat behind a login, with an input screen

[SPEC-005](../specs/SPEC-005-phase-2-web-chat-and-input-screen.md) and
[ADR-0018](../adr/0018-phase-2-web-chat-and-input-screen.md): the same chat agent, reached from a
browser by a signed-in person, with the question screened before any model reads it. The proof to run
is [Lab 04](../labs/04-web-chat-and-input-screen.md).

```
 browser (React page, static files, strict CSP) ──httpOnly cookie──▶ gateway (FastAPI, 127.0.0.1:8000)
    gateway:  Entra ID sign-in (OIDC code + PKCE; ID token checked once, then dropped)
              allow-list ─▶ Origin + CSRF header ─▶ size cap ─▶ rate limit
    ▼
 chat.ask  SCREEN (thalam_agent.screen, before the graph, fails closed; PII, rules, DeBERTa + cloud shield, topic)
              1 PII and secrets  Presidio + spaCy   ─▶ redacted, and the user is told
              2 injection        DeBERTa base       ─▶ blocked at 0.5: plain reply, no model call
              3 topic rail       MiniLM similarity  ─▶ blocked below 0.35: plain reply, no model call
    ▼
 the slice-1 and slice-2 graph (pick ─▶ run ─▶ phrase), in the gateway's process
    ▼
 Server-Sent Events: screen ─▶ facts ─▶ summary | note ─▶ done   (every value escaped; plain text)
 audit_event row: the user's Entra object id, plus the screen's verdicts (names and counts, no value)
```

- **Why the screen runs in `chat.ask`.** LangGraph stores a turn's input before any node runs, so a
  screen inside the graph would already have written the raw question. In `ask`, no checkpoint, audit
  row, trace or prompt can hold a redacted value, and `make chat` is screened too.
- **Who can do what.** Unchanged: the gateway adds no write path and no database grant. The agent's
  role still cannot read `audit_event`.
- **What the browser holds.** One `httpOnly`, `SameSite=Lax` cookie. No Entra token is stored on
  either side; the gateway keeps only the user's object id and sign-in name, in memory.
- **A wrong verdict is a layer failing, not the defence failing.** Two attacks in twenty passed the
  classifier in the eval; what follows is a pick that sees no Jira text, a read-only role and an
  output guard. A refused benign question is visible, and the person can rephrase.
- **Limits.** One turn at a time, one process, sessions in memory: each right for one user.
- **Cost:** ₹0 (an Entra app registration is free; the screen runs on the CPU).

## Built today: Phase 2, slice 4, ServiceNow change status and written policies

[SPEC-006](../specs/SPEC-006-phase-2-servicenow-read-and-foundry-iq.md) and
[ADR-0019](../adr/0019-phase-2-servicenow-read-and-foundry-iq.md): two more menu entries, `change` and
`policy`, which close Phase 2. The proof to run is [Lab 05](../labs/05-servicenow-and-foundry-iq.md).

```
 pick ─▶ change  ─▶ ServiceNow Table API, GET only, change_request where correlation_id = <component>@<version>
                     (read user: itil + snc_read_only; redirects refused; https and .service-now.com only)
                     shows number, state, approval, window, risk, type; adds a line when the graph and
                     ServiceNow disagree about approval. The change's description is data: never printed.
      ─▶ policy  ─▶ Foundry IQ on the Free tier (Azure AI Search, centralindia): one keyword index,
                     one knowledge source, one knowledge base; the agent holds the QUERY key only
                     passages print as quotes; the model sees them only inside the data block
```

- **Who can do what.** The agent's ServiceNow user cannot write (`make sandboxes` proves a `403`) and
  its search key cannot write (`make kb-check` proves a `403`). The seed user and the admin key are used
  only by `make snow-seed` and `make kb-load`, never by the agent.
- **What the instance showed.** ServiceNow's change model refuses scripted jumps to `Closed`, so
  sandbox changes are `New` and `Normal`; the planted disagreements rest on approval.
- **What Azure showed.** No free capacity in `eastus2`, so the search service sits in `centralindia`
  (a second allowed region); a knowledge base needs semantic search on, set once with the CLI.
- **Cost:** ₹0 (a free developer instance and the Free search tier).

Not built yet: group filtering, Slack approval, the watch and rollback. The graph does not work out compound
questions, such as "is payments-api safe to release before ledger-svc?": each needs a menu entry first.

## Built today: Phase 3, slice 1 (proposals, one policy and an executor) and slice 2 (Slack approval and resume)

[SPEC-007](../specs/SPEC-007-phase-3-proposals-policy-and-executor.md) and
[ADR-0020](../adr/0020-phase-3-proposals-policy-and-executor.md): the first time Thalam changes
anything. The agent can only *ask*; a person decides in the terminal; a separate process does it.
The proof to run is [Lab 06](../labs/06-proposals-policy-and-executor.md).

```
 "propose the release of payments-gw 3.3.0"
    ▼
 PICK    propose_release; code takes component and version from the question itself, checks both
         against a pattern and the graph, builds every word of the proposal from a template
    ▼
 POLICY  opa eval on policy/policy.rego (the one copy) ─▶ ask | never  (a missing opa is never)
    ▼
 proposal row (as thalam_agent: INSERT, SELECT)  pending, or refused with a reason ─▶ answer says "waiting"
    ▼
 make proposals / make decide ID=12 VERDICT=approve     decision row (as thalam_approver)
    ▼
 make executor    (as thalam_executor; dry-run by default)
    for each approved, unexpired, still-ask proposal:
      policy AGAIN with the graph as it is now ─▶ step 1 Jira version (found by name first)
                                               ─▶ step 2 ServiceNow change (found by correlation_id)
      one execution row per step, one outcome row at the end; a repeat run changes nothing
```

- **Who can do what.** The agent's role gained `SELECT, INSERT` on `proposal` and nothing else among
  the four new tables: it cannot see a decision, so it cannot learn whether anything was approved. The
  approver writes `decision` only. The executor reads the proposal, the decision and the graph and
  writes `execution` and `outcome` only. Nobody can update or delete any of the four, so a proposal's
  history reads back in order and cannot be rewritten. The write credentials are read by the executor's
  code alone; a test fails if agent or gateway code names one.
- **Outside text cannot get in.** A proposal is a validated component, a validated version and fixed
  words, enforced in Python and again by CHECK constraints. A planted instruction in a Jira description,
  a ServiceNow change or the chat has nowhere to go (14 planted-text eval cases).
- **The executor is cautious by default.** Dry-run records `would_do` and calls nothing, and leaves the
  proposal open. Live needs `make executor-live`, which asks first. An approval expires after four
  hours by the database's clock. Writes go only to `api.atlassian.com` (Jira) and an https
  `*.service-now.com` host, with redirects refused, and a failure is recorded from six fixed words, never
  a response body.
- **The policy fails closed.** Anything it cannot read, and a missing or broken `opa`, is `never`; there
  is no `auto`. The Rego tests caught a rule that treated an empty input as allowed.
- **Cost:** ₹0 (OPA runs locally; nothing new in Azure).

### Slice 2: a person decides in Slack, and the chat waits for the answer

[SPEC-008](../specs/SPEC-008-phase-3-slack-approval-and-resume.md). The proof to run is Lab 07.

```
 chat files a proposal ─▶ the graph pauses itself (interrupt) on the Postgres checkpointer
                           the page shows "Waiting for approval of proposal N"
 make approver (as thalam_approver, Slack over Socket Mode, outbound only)
    every ~10 s, for each open proposal:  card ─▶ reminder (15 min) ─▶ louder (30 min) ─▶ expiry (240 min)
    a click on Approve or Deny:  allow-list? ─▶ four-eyes? ─▶ the same decide code as `make decide`
    what it has said is in approval_notice (written after Slack accepted it): a restart repeats nothing
 make executor-watch (live, a pass every ~15 s) ─▶ Jira version, ServiceNow change, outcome row
 the gateway's resumer (as thalam_agent, read only on `outcome`) ─▶ resumes the paused thread once
    with one of six fixed outcome words; the card is edited to the same words
```

- **Slack is where a person decides, not where anything acts.** The approver holds the Slack tokens and
  nothing else: no model, no Jira or ServiceNow credential, no executor code (a test fails if that
  changes). Only people on `SLACK_APPROVERS` count, and the person who filed a proposal cannot decide it
  unless four-eyes is switched off on a local machine, in which case the stored reason says so.
- **A paused chat answers nothing.** A new question on a thread that waits on a proposal is refused, so
  the pause cannot be cancelled by accident and the outcome always reaches the chat.
- **Words come from code.** The card, the reminders and the resumed message are fixed sentences with a
  validated component, version and proposal number; nothing from Slack, a person, Jira or ServiceNow is
  put in them.
- **Cost:** ₹0 (Slack's free tier, Socket Mode; nothing new in Azure).

Not built yet: closing a change; releasing a Jira version; rollback.

## Built today: Phase 4, the pre-release readiness gate

[SPEC-009](../specs/SPEC-009-phase-4-readiness-gate.md), [ADR-0022](../adr/0022-phase-4-readiness-gate.md).
The proof to run is Lab 08. **The CI, scan, image, SBOM and rollback-plan evidence is seeded, not from a
real pipeline**, and every report says so.

```
 make seed-evidence (as thalam_loader) ─▶ release_evidence   (seeded CI, scan, image, SBOM, rollback)
 make check COMPONENT=... VERSION=... (as thalam_checker, read-only to Jira and ServiceNow)
    twelve checks ─▶ each pass | fail | unknown, blocking or advisory ─▶ verdict go | no-go
    one check_run + twelve check_result rows, in one transaction ─▶ a report in fixed words
 chat: "is payments-gw 3.3.0 ready?"  ─▶ reads the latest stored run (as thalam_agent, SELECT only)
 chat: "propose go for payments-gw 3.3.0" ─▶ a release_go proposal citing that run
    policy: never on a blocking failure, an unknown, or a run older than READINESS_MAX_AGE_MINUTES
    a person approves in Slack ─▶ the executor records go.record (Postgres only, no outside call)
```

- **Unknown is not a pass.** A source that is down, or evidence that is missing, makes that check
  `unknown`, and an unknown counts as a failure of its severity. Eight checks block (CI, scope, scan,
  upstream, change approval, window, freeze, order); four advise (signed image, SBOM, rollback plan,
  window overlap).
- **A go cannot be forced.** The policy refuses a go proposal that cites a run with a blocking failure
  or an unknown, or one older than the limit, and a refused proposal can never be approved. A no-go is
  always allowed, even in a freeze. The executor asks the policy again before it records anything.
- **The chat reads and never runs.** The agent role may `SELECT` the two tables and cannot write them; a
  test fails if agent or gateway code names the checker's role or its inserts.
- **Words come from code.** A reason is one of a fixed list, an evidence pointer is a key or an id, and
  the sentences come from one shared table, so nothing a person wrote reaches a report or a card.
- **Cost:** ₹0 (Postgres and the existing read-only sandboxes; nothing new in Azure).

Not built yet: real CI, scanner and registry adapters; a schedule or webhook that runs the gate by
itself; the post-release watch (Phase 6).

## Built today: Phase 5, release notes and the calendar

[SPEC-010](../specs/SPEC-010-phase-5-release-notes-and-calendar.md), [ADR-0023](../adr/0023-phase-5-notes-and-calendar.md).
The proof to run is Lab 09. **The merged pull requests are seeded, not from a real Git host**, and every
draft says so. Nothing is published: a draft is a stored row.

```
 make seed-notes-sources (as thalam_loader) ─▶ release_fact      (seeded merged pull requests)
 make notes COMPONENT=... VERSION=... (as thalam_noter, read-only to Jira, the local model words it)
    facts: jira:FIN-411, pr:payments-gw#212 ... ─▶ the model words each line, citing fact ids
    grounding check (code): a line must cite; every cite must exist; no key, version, number, link
      or markup that is not in what it cites ─▶ a refused line becomes a template line
    three renderings: engineering changelog · customer notes · CAB summary (cites the readiness run)
    one release_notes + lines + cites, in one transaction
 make calendar ─▶ thalam-calendar.ics (RFC 5545, all-day events) + this week's digest
 chat: "show the notes for payments-gw 3.2.1" / "what is going out this week?" ─▶ reads stored rows
```

- **The model words it and code decides.** The model only rewrites cited facts; it cannot add one. A line
  that cannot be traced is replaced by a template built from the fact, so a draft is always complete and
  never ungrounded. If the model is down the whole draft is templates and says "template".
- **Every line has a source.** The database refuses a line with no cite, and a cite must be a Jira issue,
  a pull request or a readiness run. The chat shows every line with its cites and the draft's age.
- **The chat reads and never drafts.** The agent role may `SELECT` the three notes tables and cannot
  write them; a test fails if agent or gateway code names the noter's role or its inserts.
- **The calendar is one function.** The feed and the digest come from the same graph, and the chat's
  "what is going out this week?" runs the digest function `make calendar` prints.
- **Cost:** ₹0. The local model words the lines; no hosted model is used (its routes allow only the pick).

Publishing the notes (SPEC-023, built 2026-12-25): the chat files a `publish_notes` proposal naming the
latest stored draft and a sha256 of its customer lines; a person approves; the executor re-reads the draft,
refuses it if the hash or the age changed, and writes the customer lines to the Jira version's description
(`jira.publish_notes`, the executor's existing token, nothing else). `make calendar CHANGES=1` adds each
release's ServiceNow change window to the feed, read with the read-only account; a release with no usable
window is named in the digest.

Not built yet: publishing notes to Confluence or Slack; real Git adapters.

## Built today: Phase 6, the post-release watch

```
make deploy ──▶ deployment + deploying, verifying        fake service ◀── scrape ── Prometheus (local)
make watch  ──▶ signals before and after ──▶ healthy | degraded | unknown (code, fixed thresholds)
                 healthy  ─▶ release_close         ─▶ Slack card ─▶ executor: close change, release version
                 degraded ─▶ release_close_issues  ─▶ Slack card ─▶ executor: record rollback advice, close with issues
                 unknown  ─▶ nothing is filed
```

- **Code decides.** Errors above 5% or 2 points over the baseline, p95 latency above 1.5 times it,
  traffic below half of it or saturation above 90% fail. A number that cannot be read makes the whole
  watch `unknown`: a watch that could not see must not say healthy.
- **A person approves, the executor writes.** The policy is asked again before each step, and a
  successful close needs a healthy watch under an hour old.
- **A freeze does not stop a close.** A release already in production must be closable; creating
  records and calling `go` are still refused.
- **The ServiceNow change must be advanced by a person** to Implement or Review first. The bot account
  may create a change and close one, not take it through approval. Until then the close step is
  `rejected` and tried again.
- **Rolling back is a person's job.** Nothing here can deploy.
- **Stand-ins:** the service being watched is a fake one, Prometheus is local, and `make deploy` takes
  the place of CD. **Cost:** ₹0.

See [ADR-0024](../adr/0024-phase-6-post-release-watch.md) and
[Lab 10](../labs/10-post-release-watch.md).

## Built: Phase 7, slice 1, the web chat on one Azure VM

`make staging-up` creates one Arm VM (`infra/envs/azure-staging`, its own Terraform state). cloud-init
installs a pinned k3s, reads the settings from Key Vault with the VM's identity into one Secret per
pod, and applies the chart in `deploy/chart`: Postgres, Ollama, a seed job and the web chat. No pod
can reach the VM's identity endpoint. The only way in is SSH from one address, then a port-forward.
The VM is deleted after the session; the guardrails and the vault stay. Booted once, 2026-12-19
([Lab 11](../labs/11-first-boot-on-azure.md), [ADR-0025](../adr/0025-phase-7-one-vm-and-its-brake.md)).

## Built and run on Azure: Phase 7, slice 2, the whole loop on the VM

The same chart adds the approver and the executor (one replica each, waiting for work), and
Prometheus with the fake service, reachable only inside the cluster. The checker, noter, deploy
stand-in and watcher run as one-off Jobs, started from the laptop over SSH (`make staging-run`). Each
process has its own database role and Secret. The executor starts in dry-run; `make staging-live`
adds the write settings for one session and `make staging-dry` removes them from the VM and the
vault. `make staging-records` copies the records off before the VM is deleted
([Lab 12](../labs/12-the-whole-loop-on-the-vm.md),
[ADR-0026](../adr/0026-phase-7-write-tokens-on-the-session-vm.md)). Run on 2026-12-23; the watch
job reaches Prometheus by its Service name, `prometheus`, which the watcher accepts beside loopback
(ACR-018).

## Built, not yet run on Azure: Phase 7, slice 3c, the restore drill

`make staging-down` first dumps the VM's Postgres (data only, inside the database container as its
own admin role) over SSH to `backups/` on the laptop, with a record of row counts and a hash, and
refuses to delete when the dump fails; `--no-dump` is the one way past. `make staging-restore` loads
a dump into the next VM after checking the hash, and compares the counts afterwards. No Azure
resource is added ([Lab 15](../labs/15-restore-drill.md),
[ADR-0029](../adr/0029-phase-7-database-dump-to-the-laptop.md)).

## Built, not yet run: Phase 7, slice 3a, a signed image

On `main`, the image build scans with Trivy, makes a CycloneDX parts list, pushes, signs the digest
with cosign (keyless) and records provenance and the parts list in GitHub's attestation store.
`make staging-up` creates nothing unless the digest was built that way
([Lab 13](../labs/13-a-signed-image.md),
[ADR-0027](../adr/0027-phase-7-signed-image-checked-before-the-vm.md)).

## Built, not yet run: Phase 7, slice 3b, Flux, a signature rule and promotion

The VM boot installs Flux, which reads this repository and applies Kyverno, then the rule that the
app image must be signed by `images.yml` on `main`, then the chart. It holds no git credential.
`make staging-verify` records that an image passed; `make promote` opens the pull request that moves
that digest and commit to prod; `make prod-up` runs them in prod's own session, dry-run only. The
rule ran in audit on the first staging boot and now refuses
([Lab 14](../labs/14-flux-and-promotion.md),
[ADR-0028](../adr/0028-phase-7-flux-kyverno-and-promotion.md)).

```
git (main) ──▶ Flux on the VM ──▶ Kyverno ──▶ signature rule ──▶ app (by digest)
staging passes ──▶ make staging-verify ──▶ make promote ──▶ PR, merged by a person ──▶ prod
```

## Components: the full design (Phases 2 to 8; Phases 2 to 6 are built)

The collector here reads Jira, Git, CI/CD and Prometheus. In Phase 1 it reads a folder of files.

```
                 ┌────────────── read-only ──────────────┐
 Jira ──┐        │                                       │
 Git ───┤        ▼                                       │
 CI/CD ─┼─▶ collector ─▶ Postgres ◀─ agent (LangGraph) ──┘ reads via read-only clients / MCP
 Prom ──┤   (events)     + pgvector     │   graphs: chat, readiness, notes,
 Kaval ─┘                               │           post_release_watch, cab_summary
                                        │   guard: in → screen → model → out
                                        │   model: router → Ollama (local) or Claude on
                                        │          Microsoft Foundry; knowledge: Foundry IQ
                                        ▼
                                    proposals ─▶ policy (OPA) ─▶ auto / ask / never
                                                                    │
                               web chat ◀─ gateway (FastAPI) ─▶ Slack approval card
                                                │ decision row
                                                ▼
                                            executor ─▶ Jira · ServiceNow · Confluence ·
                                                │       calendar · Slack announcements
                                                ▼
                                    executions, outcomes ─▶ graph resumes (checkpoint)
```

Hosted pieces ([ADR-0012](../adr/0012-microsoft-foundry-and-azure.md)): Claude on Microsoft
Foundry, reached only through the router; Foundry IQ (Free or Serverless tier) serves release
policies, runbooks, CAB rules and freeze calendars from Phase 2. Postgres stays the system of
record for the release graph. Phase 7 hosts the services on Azure.

**Cost guardrails around the hosted model** ([ADR-0014](../adr/0014-azure-cost-guardrails.md)),
outside the application and built with Terraform (`infra/`):
- Azure Policy on Thalam's resource group (one model, one deployment type, a capacity cap);
- two budgets whose brake-line alerts go to an action group;
- an Automation runbook that deletes the deployment, started by that action group and every night;
- `make foundry-up` / `foundry-down`, which own the deployment, and `make azure-sweep`, which
  checks it.

None of these is reachable from `agent` or `executor`.

## Core entities

The twenty-four tables below exist (migrations 0001 to 0009, live contract K1). Three kinds: a mirror
is made to match its file on every load, a written-once table only gains rows, and the append-only
tables are `audit_event` (never read back by the agent), `model_call` (read back for the cap), the
proposal chain, whose four tables are written by three different roles, the three readiness tables, the four release-notes tables and the three watch tables.

| Table | Meaning |
|---|---|
| `component` | a deployable service, from `catalog-info.yaml`: owner team, type, lifecycle. Mirror; `retired_at` is set when it leaves the catalog, and it is never deleted |
| `dependency` | component → component, from Backstage `dependsOn`. Mirror; it carries no version |
| `release` | component + version (+ Jira version id). Written once |
| `release_need` | a release's need of an upstream component's version range, such as `>=1.8.0`. Written once |
| `release_event` | every state change and re-plan of a release, with its time and window; the current state and window are the latest events. Written once |
| `release_item` | the Jira issues in that release: key, summary, status. Mirror |
| `calendar_window` | freeze and blackout windows. Mirror |
| `audit_event` | one row per chat turn: who, which thread, the question (capped), the lookup picked, its component and version, the outcome, the guard's verdict and the model. Append-only for the agent |
| `model_call` | one row per model call, local or hosted: the step (pick or phrase), the provider, the model, tokens in and out, cost in US dollars, latency, the outcome and a short reason such as `parked` or `cap`. No text from a person. Append-only; the agent may read it, because the cap sums it |
| `proposal` | what the agent wants done: a release's records (a Jira version and a ServiceNow change) or, from Phase 4, a go or no-go for a release resting on one readiness run (`check_run_id`), the validated component and version, the policy's class (`ask` or `never`) and reason, and `pending` or `refused`. No outside text. Append-only; the agent inserts it and reads it back to find a duplicate |
| `decision` | a person's approve or deny for one proposal, with who and a reason capped at 200 characters. One per proposal. Written by `thalam_approver` only; the agent cannot even read it |
| `execution` | one row per executor step: `jira.create_version`, `servicenow.create_change` or `go.record` (which writes nothing outside Postgres), and `done`, `already_done`, `would_do` or `failed` with a short reason from our own vocabulary. Written by `thalam_executor` only |
| `outcome` | the proposal's final result: `done`, `partial`, `failed`, `denied`, `expired` or `refused`. One per proposal. Written by `thalam_executor` only |
| `check_run` | one run of the readiness gate for one release: when, the verdict `go` or `no-go`, whether the evidence was `seeded` or `live`, and who asked. Append-only; written by `thalam_checker` only. Named `check_run` because `check` is a reserved word in SQL |
| `check_result` | one row per check in a run: the check's name, `blocking` or `advisory`, `pass`, `fail` or `unknown`, a reason from a fixed list and an evidence pointer (a key or an id, never prose). Written by `thalam_checker` only |
| `release_evidence` | the seeded CI, scan, image, SBOM and rollback-plan evidence for a release, until a real adapter replaces it. Append-only; written by the loader |
| `approval_notice` | what the Slack approver has already said about a proposal: `card`, `reminder`, `escalation`, `expired` or `final`, with the channel and message time Slack gave. One per proposal and kind, so a restart never repeats a message. Written by `thalam_approver` only |
| `alert_state` | one row per app alert rule (`failure`, `refusals`, `dropped`, `slow`): is it firing, and since when; plus a `heartbeat` row the alert loop touches every round. Written by `thalam_approver` only (SPEC-019) |
| `release_fact` | the seeded merged pull requests behind a release (a ref such as `payments-gw#212`, a capped title, an `internal` flag), until a real Git adapter replaces them. Append-only; written by the loader |
| `release_notes` | one draft of a release's notes: when, where the Jira status came from (`live`, `stored`, `none`), whether the pull requests were `seeded`, whether the `model` or the `template` wrote it, and how many lines fell back to a template. Append-only; written by `thalam_noter` only |
| `release_note_line` | one line of one audience's rendering (`engineering`, `customer` or `cab`), in order, with a flag for a template line. Append-only |
| `release_note_cite` | the fact a line came from: a Jira issue, a pull request or a readiness run (`check:none` when none exists). A line is never stored without one. Append-only |
| `deployment` | a release put into production: when and by whom. Append-only; written by the loader, as the stand-in for CD |
| `watch_run` | one post-release watch of a deployment: when, the window, and `healthy`, `degraded` or `unknown`. Append-only; written by `thalam_watcher` only |
| `watch_signal` | the four numbers of a run, before and after, each `pass`, `fail` or `unknown`. Append-only |

LangGraph's three checkpoint tables live in schema `agent`, apart from these.

The proposal chain is Kaval's and arrived with SPEC-007 in Phase 3; the readiness tables arrived with
SPEC-009 in Phase 4; the release-notes tables arrived with SPEC-010 in Phase 5 and the watch tables with SPEC-011 in
Phase 6.

## Release life cycle

`planned → scoped → ready → change_approved → deploying → verifying →
released | rolled_back | cancelled`. A step moves one state at a time. `cancelled` can follow
`planned`, `scoped`, `ready` or `change_approved`, and `rolled_back` can follow `deploying`,
`verifying` or `released`.

In Phase 1 these states are facts read from the release manifests: no check moves a release and no
proposal exists. From Phase 3, each arrow that touches an outside system is a proposal.

## Trust boundaries

1. Users → gateway (login, limits).
2. Outside text → agent (guard layer 4).
3. Agent → proposals (the only write).
4. Executor → outside systems (scoped bot accounts, idempotency keys).
5. Loader → release history (built in Phase 1): Postgres grants let `thalam_loader` only insert
   into `release`, `release_need` and `release_event`, and let `thalam_reader` only read (K2).
6. Agent → approval (built in Phase 3, slice 1): the agent's role can insert and read a `proposal` and
   cannot see a `decision`, so nothing it says can approve itself. `thalam_approver` writes the
   decision and `thalam_executor` acts on it; neither can write a proposal (K2).
7. Executor → Jira and ServiceNow: the only code that holds a write credential, which it reads from
   settings no agent or gateway code may name. It starts in dry-run, and each step is found-or-created
   in the outside system by name or `correlation_id` before it writes.
