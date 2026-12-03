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

Not built yet: the agent, guard, gateway, executor, policy and web chat, Ollama, Langfuse and
Foundry IQ. Phase 1 calls no model.

## Components: the full design (Phases 2 to 8, not built)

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

The seven tables below exist (migration 0001, live contract K1). Two kinds: a mirror is made to
match its file on every load, and a written-once table only gains rows.

| Table | Meaning |
|---|---|
| `component` | a deployable service, from `catalog-info.yaml`: owner team, type, lifecycle. Mirror; `retired_at` is set when it leaves the catalog, and it is never deleted |
| `dependency` | component → component, from Backstage `dependsOn`. Mirror; it carries no version |
| `release` | component + version (+ Jira version id). Written once |
| `release_need` | a release's need of an upstream component's version range, such as `>=1.8.0`. Written once |
| `release_event` | every state change and re-plan of a release, with its time and window; the current state and window are the latest events. Written once |
| `release_item` | the Jira issues in that release: key, summary, status. Mirror |
| `calendar_window` | freeze and blackout windows. Mirror |

Not built yet, and added by the phase that needs it: `audit_event` and the LangGraph checkpoint
tables in Phase 2; `proposal` → `decision` → `execution` → `outcome`, Kaval's chain unchanged, in
Phase 3; `check` and `check_result` in Phase 4.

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
