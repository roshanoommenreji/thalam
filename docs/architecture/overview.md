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
 chat.ask  SCREEN (thalam_agent.screen, before the graph, fails closed)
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

Not built yet: group filtering, Slack, the executor and policy. The graph does not work out compound
questions, such as "is payments-api safe to release before ledger-svc?": each needs a menu entry first.

## Components: the full design (Phases 2 to 8; Phase 2 is built)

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

The nine tables below exist (migrations 0001 to 0003, live contract K1). Three kinds: a mirror
is made to match its file on every load, a written-once table only gains rows, and the agent's two
append-only tables are `audit_event` (never read back by it) and `model_call` (read back for the cap).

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

LangGraph's three checkpoint tables live in schema `agent`, apart from these.

Not built yet, and added by the phase that needs it: `proposal` → `decision` → `execution` →
`outcome`, Kaval's chain unchanged, in Phase 3; `check` and `check_result` in Phase 4.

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
