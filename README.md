# Thalam

**താളം** — *the beat that keeps the ensemble in time.*

**A release coordinator that is allowed to think, but not allowed to act.**

Many teams, each releasing on its own schedule, each depending on someone else's API. Thalam keeps one central view of every release in flight, checks each one before and after it goes
out, opens the Jira release and the ServiceNow change, keeps the release notes and the calendar
current — and answers questions about all of it in chat. Nothing is created, changed or
announced until a person approves.

Sibling of [Kaval](https://github.com/roshanoommenreji/kaval), and built the same way.

```
 Jira ─┐                                                      ┌─▶ Jira fixVersion
 Git ──┤                                                      ├─▶ ServiceNow change
 CI ───┼─▶ collect ─▶ release graph ─▶ LangGraph ─▶ proposal ─┤   (executor only,
 CD ───┤   (read-     (components,     agent       ─▶ policy  ├─▶ release notes
 Prom ─┤    only)      dependencies,   (read-only) ─▶ approve?├─▶ calendar / Slack
 Kaval ┘               calendar)          ▲                    └─▶ rollback proposal
                                          │                               │
                              chat (web + Slack) ◀── guardrails ──▶ measure (post-release)
```

## The design in three sentences

1. **The part that thinks has no power.** The LangGraph `agent` holds read-only credentials; its
   only outputs are chat replies and rows in `proposals`. A separate `executor` holds the scoped
   Jira and ServiceNow accounts and acts only on approved proposals.
2. **Every release is checked against the whole graph, not alone.** Components and their
   dependencies come from a service catalog (Backstage `catalog-info.yaml`), so "can X go out?"
   is answered from what X depends on and what depends on X.
3. **Guardrails are layers, not a library.** Identity, input screening, untrusted-text handling,
   read-only tools, schema-checked output, policy and evals each stop a different failure.

## How it is being built

Phase 1 is built: a collector that reads a folder of files, Postgres, and the graph queries behind
`make ask`. The rest is the design, and each part arrives in its phase ([ROADMAP](ROADMAP.md)).

| Part | What it does | Can it change things? | State |
|---|---|---|---|
| `collector` | Reads Jira, Git, CI/CD, Prometheus (later Kaval); writes events | No | Phase 1 reads a company folder of files: built |
| `agent` | LangGraph graphs: chat, readiness, notes, post-release watch; writes proposals | **No** | Phase 2: planned |
| `guard` | Input and output guardrails, shared by every graph | No | Phase 2: planned |
| `policy/` | Rego: `auto` / `ask` / `never`, freeze windows, dependency rules | Decides only | Phase 3: planned |
| `gateway` | FastAPI: chat API (streaming), Slack, webhooks, iCal feed, login | Records decisions only | planned |
| `executor` | Jira, ServiceNow, Confluence, calendar, Slack announcements | **The only part that can** | Phase 3: planned |
| `web` | The chat app | No | planned |
| Postgres + pgvector | Phase 1: components, dependencies, releases with their needs and events, Jira items, calendar windows. Later: checks, proposals, decisions, outcomes, LangGraph checkpoints, notes index | Release history is written once, enforced by grants | Phase 1: seven tables, built |
| Langfuse | LLM traces, prompt versions, eval scores | No | Phase 2: planned |
| Microsoft Foundry | Claude (hosted model, behind the router); Foundry IQ knowledge base for policies and runbooks (Phase 2) | No | the deployment is parked by default ([ADR-0014](docs/adr/0014-azure-cost-guardrails.md)) |

Stack and conventions: [ADR-0002](docs/adr/0002-inherit-kavals-stack-and-conventions.md); the cloud
is Azure and the hosted model is Claude on Microsoft Foundry
([ADR-0012](docs/adr/0012-microsoft-foundry-and-azure.md)).
Architecture: [overview](docs/architecture/overview.md). What already exists:
[prior art](docs/prior-art.md).

## Status

| | |
|---|---|
| **Phase** | 1 — The release graph, local ([SPEC-002](docs/specs/SPEC-002-phase-1-release-graph.md), [ADR-0015](docs/adr/0015-phase-1-shape.md)): built, waiting for [Lab 01](docs/labs/01-release-graph.md) to be run. Phase 0 (foundations, started 2026-11-18) still has an open item ([ROADMAP](ROADMAP.md)) |
| **Decided** | Name Thalam, key `THL`; budget at most ₹1,500 a month, the model ₹1,000 (ADR-0013); local + hosted model router, hosted on Claude in Microsoft Foundry; Azure, not AWS (ADR-0012); web chat + Slack; Jira Cloud and ServiceNow PDI sandboxes |
| **Running cost** | ₹0 for Phase 1: it runs on the laptop. The Claude deployment is parked by default ([ADR-0014](docs/adr/0014-azure-cost-guardrails.md)) |

## Repository map

What exists today. A phase creates its own folders when it builds them.

| Path | What lives there |
|---|---|
| `services/collector/` | `thalam_collector`: reads the company folder, checks every file, loads Postgres (`make load`) |
| `services/shared/` | `thalam_shared`: the table models, one engine per database role, the graph queries, the graph reader and `make ask` |
| `migrations/` | Alembic: migration 0001, the seven release-graph tables |
| `evals/company/` | The fixture company (SPEC-002): a Backstage catalog, release manifests, Jira-shaped files and a calendar |
| `infra/` | Terraform modules and environments: the Azure cost guardrails |
| `scripts/` | `dev/`, `ops/`, `tracking/` |
| `docs/` | ADRs, specs (AI-DLC, [ADR-0010](docs/adr/0010-ai-dlc-spec-driven-workflow.md)), labs, runbooks, journal, architecture, cost |
| `blueprint/` | The Melam method's record of this repository: the as-is architecture, frozen contracts K1–K11, change records and work packages |
| `.github/` | CI and CodeQL workflows, Dependabot, the ruleset for `main` |
| top level | `compose.yaml` (Postgres, `make db-up`), `Makefile` (`make help`), `alembic.ini`, `pyproject.toml` with `uv.lock`, `.env.example`, `melam.toml` |

Planned, not created yet: more packages under `services/` (agent, guard, gateway, executor), `web/`,
`policy/`, `deploy/`, and in `evals/` the golden questions and the injection set (Phase 2).
