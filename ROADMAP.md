# Roadmap

Same shape as Kaval's: phases are sequential and gated, every phase ends in something
demonstrable, and every phase can be paused without lost state.

This file is the record. The Jira board (`THL`) and any planning board follow it; when they
disagree, update this file.

**Status 2026-12-26: v1 is complete.** Phases 0 to 8 are built and proved; every THL story is Done. Two findings stay open on purpose in `docs/security/findings.md` (F-2 placeholder end dates, F-3 held-out screen half 50 of 53). What comes next is "Beyond v1" below.

Legend: `[ ]` not started · `[~]` in progress · `[x]` done · `[-]` retired

---

## Phase 0 — Foundations · `[x]`

- [x] Project charter, CLAUDE.md, README, roadmap (2026-11-18)
- [x] Prior-art survey ([docs/prior-art.md](docs/prior-art.md))
- [x] ADR-0001 to ADR-0009 written and Accepted
- [x] Platform switch: Microsoft Foundry and Azure replace the direct Anthropic API and AWS
      ([ADR-0012](docs/adr/0012-microsoft-foundry-and-azure.md), 2026-11-22)
- [x] **Decisions closed 2026-11-18:**
  - D-1 Cost: plan $50, alarms $70 / $85, brake $95 ([ADR-0008](docs/adr/0008-cost-ceiling.md));
    since 2026-11-22 in rupees: at most ₹1,500 a month, the model ₹1,000 ([ADR-0013](docs/adr/0013-cost-ceiling-1500-inr.md))
  - D-2 Name **Thalam**, Jira key **THL** ([ADR-0009](docs/adr/0009-name-and-jira-key.md))
  - D-3 Model: local + hosted router ([ADR-0006](docs/adr/0006-model-provider-and-routing.md));
    hosted is Claude on Microsoft Foundry since 2026-11-22 ([ADR-0012](docs/adr/0012-microsoft-foundry-and-azure.md))
  - D-4 Sandboxes: a free Jira Cloud site and a ServiceNow Personal Developer Instance; never a
    real company tenant
  - D-5 Web chat + Slack approvals ([ADR-0007](docs/adr/0007-chat-surfaces.md))
- [x] AI-DLC spec-first workflow adopted, hand-rolled ([ADR-0010](docs/adr/0010-ai-dlc-spec-driven-workflow.md),
      [spec template](docs/specs/TEMPLATE.md)); from Kaval KAV-120 (2026-11-18)
- [x] Requirement-to-test check in CI: a requirement ID with no citing test fails (KAV-120 Stage 2;
      `scripts/dev/spec_coverage.py`, THL-14, 2026-11-18)
- [x] SPEC-001 for Phase 0 and SPEC-002 for Phase 1 drafted and approved before building
      (SPEC-001 approved 2026-11-18;
      [SPEC-002](docs/specs/SPEC-002-phase-1-release-graph.md) approved 2026-11-23, THL-27)
- [x] Sign up: Jira Cloud free site (project `THL`), ServiceNow developer program + PDI, Slack
      workspace app, Claude on Microsoft Foundry in Thalam's own Azure resource group (THL-20,
      THL-24; proofs in [Lab 00](docs/labs/00-foundations.md), 2026-11-22)
- [x] Git repo `thalam`, GitHub, branch protection, CI skeleton (ruff, mypy, pytest, gitleaks, CodeQL)
      (public since 2026-11-18, ruleset on `main`; THL-11, THL-18, THL-19)
- [x] Jira project + epics mirroring this roadmap (THL-1 to THL-9, THL-10, 2026-11-18)
- [x] Azure budgets **before** the model deployment: ₹1,500 (alerts 70 / 85 / 95 %) and ₹1,000 on
      the model (ADR-0013; created by Terraform before the deployment, THL-24, 2026-11-22)
- [x] Progress dashboard: `make dashboard` builds it from this file, the specs and labs, git,
      [architecture.toml](docs/architecture/architecture.toml) and saved copies of Jira and Azure
      (THL-25, 2026-11-22)
- [x] Azure cost guardrails **before** the model deployment
      ([ADR-0014](docs/adr/0014-azure-cost-guardrails.md), THL-24; the brake moved here from
      Phase 2): parked by default (`make foundry-up` / `foundry-down`), capacity 1, Azure Policy
      (Haiku, Global Standard, a cap of 3, one region), the brake at ₹1,425 / ₹1,000 and nightly,
      `make azure-sweep`, and a test that the numbers agree

Phase 0 closed on 2026-12-11: [SPEC-001](docs/specs/SPEC-001-phase-0-foundations.md) is Built. R20's
72-hour limit was removed, so how late a model charge reaches the budgets is unmeasured.

**Exit gate:** sandboxes reachable with read-only tokens; CI green on an empty package; the model
deployment parked and `make azure-sweep` clean.

## Phase 1 — The release graph, local · `[x]`

[SPEC-002](docs/specs/SPEC-002-phase-1-release-graph.md) (THL-27); its shape is
[ADR-0015](docs/adr/0015-phase-1-shape.md). The proof to run is [Lab 01](docs/labs/01-release-graph.md).

- [x] Data model: `component`, `dependency`, `release`, `release_need`, `release_event`,
      `release_item`, `calendar_window`. Releases, needs and events are written once, and the
      database's grants enforce it (THL-30, THL-31, 2026-11-27)
- [x] Components and dependencies loaded from Backstage `catalog-info.yaml` files, with the rest of
      the company folder, by `make load` (THL-33, THL-34, THL-35; 2026-11-28 to 2026-12-03)
- [x] **A fixture company**: 8 services across 4 teams with a real dependency web
      (`web-shop → cart-api → pricing-svc → ledger-svc`), synthetic Jira data (`evals/company/`)
      (THL-36, 2026-11-29)
- [x] Compose stack: Postgres + pgvector only. Ollama and Langfuse move to Phase 2, their first user
      (THL-29, 2026-11-23)
- [x] Dependency queries: upstream / downstream / release order / what must ship first, and `make ask`
      (THL-32, THL-37, THL-38; 2026-11-28 to 2026-11-30)

Phase 1 closed on 2026-12-04: Lab 01's evidence is recorded (#44, SPEC-002-R15, THL-39) and
SPEC-002 is Built (WP-07). THL-2 moves to Done in Jira by Roshan.

**Exit gate:** "what must ship before `cart-api 2.3`?" answered from the database, no model.

## Phase 2 — Read-only chat agent · `[x]`

Built in four slices (2026-12-11): [SPEC-003](docs/specs/SPEC-003-phase-2-chat-answers-safely.md),
a command-line agent that answers safely on a local model (**built 2026-12-12**, its shape is
[ADR-0016](docs/adr/0016-phase-2-chat-agent-shape.md), its proof [Lab 02](docs/labs/02-chat-answers.md));
[SPEC-004](docs/specs/SPEC-004-phase-2-hosted-pick-and-tracing.md), a hosted pick, the router with its cap and
tracing (**built 2026-12-13**, its shape is [ADR-0017](docs/adr/0017-phase-2-hosted-pick-and-tracing.md), its proof
[Lab 03](docs/labs/03-hosted-pick-and-traces.md)); [SPEC-005](docs/specs/SPEC-005-phase-2-web-chat-and-input-screen.md), web chat, Entra login and the input screen (**built 2026-12-13**, its shape is [ADR-0018](docs/adr/0018-phase-2-web-chat-and-input-screen.md), its proof [Lab 04](docs/labs/04-web-chat-and-input-screen.md)); [SPEC-006](docs/specs/SPEC-006-phase-2-servicenow-read-and-foundry-iq.md), ServiceNow change read and Foundry IQ policies (**built 2026-12-13**, its shape is [ADR-0019](docs/adr/0019-phase-2-servicenow-read-and-foundry-iq.md), its proof [Lab 05](docs/labs/05-servicenow-and-foundry-iq.md)).

- [x] LangGraph chat graph with read-only lookups (graph queries, calendar windows, Jira read),
      Postgres checkpointer, per-user threads. Pick, run, phrase; facts print first (THL-3, SPEC-003)
- [x] ServiceNow read in the chat graph: a `change` lookup over the Table API, GET only, with a line when the graph and ServiceNow disagree (SPEC-006, ADR-0019; a new developer instance, read-only user)
- [x] Guardrails v1, the parts that need no web chat ([ADR-0005](docs/adr/0005-layered-guardrails.md)):
      untrusted-text handling (flatten, cap, label), the pick checked against a schema, the
      summary checked against the facts, a separate database role (SPEC-003)
- [x] Guardrails v1, the rest: real identity (Microsoft Entra ID, an allow-list, a server-side session) and
      the input screen (personal data, injection, topic rail; fails closed), p95 343 ms warm (SPEC-005, ADR-0018)
- [x] A web chat: a React page the gateway serves under a strict CSP, the answer streamed as facts then summary (SPEC-005)
- [x] Model router ([ADR-0006](docs/adr/0006-model-provider-and-routing.md)): Ollama locally, Claude
      on Microsoft Foundry hosted, model IDs priced on the day, Haiku first, the $10 (about ₹950) monthly cap in code.
      Only the pick may go hosted, off by default (SPEC-004, ADR-0017).
      The automated brake already exists from Phase 0 (ADR-0014); raising capacity above the
      cap of 3 redoes ADR-0014's arithmetic first
- [x] Foundry IQ knowledge base on the Free tier, a `policy` lookup over eight documents for release policies,
      runbooks, CAB rules and freeze calendars; passages are printed as quotes, never as facts the model reads
      (SPEC-006, ADR-0019). Postgres stays the record for the release graph (ADR-0012)
- [x] Tracing to Langfuse; token cost per conversation recorded (SPEC-004: one trace per turn, metadata only;
      a `model_call` row per model call)
- [x] Eval harness: 26 golden release questions + 12 injection cases (was 20 + 10 before SPEC-006) (Kaval ADR-0018, 0072),
      as a CI gate: the `evals` job, a required check on `main` (SPEC-003, ACR-004)
- [x] Langfuse is Cloud Hobby (EU), not a Compose service: self-hosting needs about 25 GiB across six
      services (SPEC-004 question 2, ADR-0017). Ollama is the copy installed on the laptop, not a
      Compose service either (SPEC-003 question 8, 2026-12-11)
- [x] `audit_event` table (migration 0002; one append-only row per chat turn)
- [x] `model_call` table (migration 0003; one append-only row per model call, no free text)

**Exit gate:** evals pass; an injection planted in a Jira description changes nothing. Met for the
command-line slice on 2026-12-12 (SPEC-003), and the hosted pick, the cap and the traces were proved live on
2026-12-13 (SPEC-004); met for ServiceNow and the policy documents on 2026-12-13 (SPEC-006), which closes Phase 2.

## Phase 3 — Proposals, policy, approval, executor · `[x]`

Cut in two (2026-12-14): [SPEC-007](docs/specs/SPEC-007-phase-3-proposals-policy-and-executor.md), the safe core: proposals, policy, a decision from the terminal and the executor (**approved 2026-12-14**); then SPEC-008, the Slack approval card, reminders, escalation and `interrupt()` with resume.

- [x] Proposal schema and the `propose_*` tools (the agent's only "write") (SPEC-007)
- [x] OPA policy: every action `ask`; `never` list (e.g. close a change as successful without a
      post-release check, release into a freeze window) (SPEC-007)
- [x] Slack approval card (Kaval ADR-0026, 0048: reminder, escalation, expiry) (SPEC-008; live proof 2026-12-17, Lab 07)
- [x] Executor: **create Jira version** and **create ServiceNow change** (Change Management API),
      idempotent, with scoped bot accounts (SPEC-007; live proof 2026-12-16, Lab 06)
- [x] LangGraph `interrupt()` → resume on the executor's recorded outcome (SPEC-008; built and tested, not yet seen live in the web chat, Lab 07)
- [x] `proposal` → `decision` → `execution` → `outcome` tables (SPEC-007)

**Exit gate:** a person approves in Slack; a Jira version and a ServiceNow change appear in the
sandboxes; a denied proposal changes nothing.

## Phase 4 — Pre-release readiness gate · `[x]`

[SPEC-009](docs/specs/SPEC-009-phase-4-readiness-gate.md), Lab 08. **CI, scan, image, SBOM and rollback-plan evidence is seeded, not from a real pipeline**; Jira scope, the ServiceNow change, the graph and freezes are real.

- [x] Checks as code (twelve; eight block, four advise): CI green on the release commit; scope (all fixVersion issues done); security
      scan with no criticals; signed image + SBOM; upstream dependencies released or compatible;
      change approved and inside its window; not in a freeze; rollback plan present
- [x] A readiness report per release, and a **go / no-go proposal**
- [x] Cross-release conflict detection (two dependent components in the same window)
- [x] `check_run`, `check_result` tables (and `release_evidence`)

## Phase 5 — Release notes and calendar · `[x]`

[SPEC-010](docs/specs/SPEC-010-phase-5-release-notes-and-calendar.md), Lab 09. **The merged pull requests are seeded, not from a real Git host**; Jira issues, the readiness run and the calendar windows are real. Drafts are stored and nothing is published.

- [x] Notes drafted from Jira + merged PRs; **every line cites its source** (grounding check in code, template fallback)
- [x] Audiences: engineering changelog, customer notes, CAB summary
- [x] Release calendar with freeze windows; iCal (RFC 5545) feed; weekly digest
- [x] Publishing the notes through the executor; ServiceNow change windows in the feed (SPEC-023, built and live-checked 2026-12-25, [Lab 22](docs/labs/22-publishing-notes.md))

## Phase 6 — Post-release verification · `[x]`

- [x] Watch golden signals vs the pre-release baseline for a set window (SPEC-011; live proof
      2026-12-18, Lab 10)
- [x] Healthy → propose "release Jira version, close change successful"; degraded → propose
      rollback and "close change with issues" (SPEC-011; rollback is recorded, never carried out)
- DORA's metrics moved after Phase 7 (Roshan, 2026-12-18); see below

## Phase 7 — Kubernetes and Azure · `[x]`

Kaval's path, moved to Azure ([ADR-0012](docs/adr/0012-microsoft-foundry-and-azure.md)):

1. Extend Phase 0's budgets to cover hosting and wire the ₹1,425 brake (stop staging). Inside
   ₹1,500 a month nothing can run all month (the smallest suitable Arm VM is about ₹4,700), so
   hosting starts on demand and parks when idle, or stays on local k3d (ADR-0013).
2. k3d, then k3s on a Cobalt Arm VM or AKS with an Arm node pool, chosen and priced on the day.
3. Helm, Flux, staging on demand, signed images, promotion by digest, restore drills.
4. Secrets move from `.env` to Azure Key Vault.

Three slices: first boot on one Arm VM with k3s ([SPEC-012](docs/specs/SPEC-012-phase-7-first-boot.md),
Built, every live proof done by 2026-12-20, [Lab 11](docs/labs/11-first-boot-on-azure.md)), then
the other services ([SPEC-013](docs/specs/SPEC-013-phase-7-full-loop-on-the-vm.md): Built, every proof done on Azure 2026-12-23,
[Lab 12](docs/labs/12-the-whole-loop-on-the-vm.md)), then delivery: a signed image with an SBOM
([SPEC-014](docs/specs/SPEC-014-phase-7-signed-image-and-sbom.md): built,
[Lab 13](docs/labs/13-a-signed-image.md)), then Flux, a signature rule and promotion
([SPEC-015](docs/specs/SPEC-015-phase-7-flux-promotion-and-admission.md): run on staging and prod
2026-12-20, one timeout defect found and fixed in the files,
[Lab 14](docs/labs/14-flux-and-promotion.md)), then the restore drill
([SPEC-016](docs/specs/SPEC-016-phase-7-restore-drill.md): built and proved on Azure 2026-12-22, [Lab 15](docs/labs/15-restore-drill.md)).

Then, before Phase 8:

- [x] DORA's key metrics per team (deployment frequency, lead time, change failure rate, time to
      restore) (SPEC-022, built and live-checked on staging 2026-12-25, [Lab 21](docs/labs/21-dora-metrics.md))

## Phase 8 — Harden and publish · `[x]`

The repo has been public since Phase 0 ([ADR-0011](docs/adr/0011-phase-0-shape.md)). Much of this
is built already (read-only agent, policy and approval, the input screen and output checks, signed
images); this phase checks it as a whole, closes the gaps below, and proves each by a test. Added
2026-12-21 (Roshan asked what was planned for security, sessions, context and similar).

- [x] Threat model, then a red-team pass against OWASP's LLM and agentic top-10 lists (SPEC-021, Built 2026-12-25; 45 cases, screen bar moved by ADR-0034)
- [x] Final access review: every role, token and service account, what it can do and when it expires (SPEC-020, Built 2026-12-25; 7 end dates are placeholders to re-check on 2027-01-31)
- [x] **Session management** (SPEC-017, Built 2026-12-24, proved on Azure)**:** an idle and an absolute timeout on the signed-in session, sign-out
      that really ends it on the server, a limit on sessions per user, and what happens when a
      person is removed from the allow-list mid-session
- [x] **Context management** (SPEC-018, Built 2026-12-25; screen bar met by SPEC-024 on 2026-12-26: 97 of 100 blocked, 2 of 60 refused)**:** a cap on tokens per turn, how a long conversation is trimmed or
      summarised, and a test that trimming never drops the safety labels on untrusted text
- [x] **Input and output security, re-tested** (SPEC-018, Built 2026-12-25; screen bar met by SPEC-024 on 2026-12-26: 97 of 100 blocked, 2 of 60 refused)**:** the input screen and the output checks (schema,
      escaping, no secrets or personal data in replies) against a larger injection set
- [x] **Rate limiting and abuse control** (SPEC-017, Built 2026-12-24)**:** per-user request limits at the gateway, so one person
      or a loop cannot use the model budget or the screen's capacity
- [x] **Alerting on the app itself** (SPEC-019, Built 2026-12-25, proved on Azure)**:** failure rate, latency and refusals, not only cost
- [x] **Audit and data retention** (SPEC-019, Built 2026-12-25, proved on Azure)**:** how long chat, proposals and audit rows are kept, and how they
      are deleted
- [x] Restore drill (SPEC-012's slice 3c) counted here if it is not done in Phase 7

Not in v1: load balancing, replicas and autoscaling. Phase 7 is one VM on purpose (cost, ADR-0025),
so there is nothing to balance; see [FS-6](docs/future-scope.md#fs-6--load-balancing-replicas-and-autoscaling).

## Beyond v1 — future scope

See [docs/future-scope.md](docs/future-scope.md): Kaval integration, Thalam as an MCP
server, multi-tenant, risk scoring from history, Work IQ and Teams, load balancing and autoscaling.
