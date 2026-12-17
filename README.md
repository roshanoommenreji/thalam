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
`make ask`. Phase 2 is built too: a read-only chat agent, `make chat` and a web chat, whose pick step can
go to Claude on Foundry (off by default, capped in code, every call recorded and traced), and which now reads ServiceNow changes and a free Foundry IQ policy index. Phase 3 has begun: the chat can file a release proposal, one policy file decides whether it may be approved, a person decides in the terminal, and a separate executor (dry-run by default) creates a Jira version and a ServiceNow change. The rest is the design, and each part arrives in its phase ([ROADMAP](ROADMAP.md)).

| Part | What it does | Can it change things? | State |
|---|---|---|---|
| `collector` | Reads Jira, Git, CI/CD, Prometheus (later Kaval); writes events | No | Phase 1 reads a company folder of files: built |
| `agent` | LangGraph graphs: chat, readiness, notes, post-release watch; writes proposals | **No** | Phase 2: the chat graph is built (`make chat`, [Lab 02](docs/labs/02-chat-answers.md), [Lab 03](docs/labs/03-hosted-pick-and-traces.md)); the rest planned |
| `guard` | Input and output guardrails, shared by every graph | No | Phase 2: built inside the chat agent: the input screen (personal data, injection, topic; [Lab 04](docs/labs/04-web-chat-and-input-screen.md)) and the output guard |
| `policy/` | Rego: `auto` / `ask` / `never`, freeze windows, dependency rules | Decides only | Phase 3: built, `ask` or `never` only ([Lab 06](docs/labs/06-proposals-policy-and-executor.md)) |
| `gateway` | FastAPI: chat API (streaming), Slack, webhooks, iCal feed, login | Records decisions only | Phase 2: the chat API and Entra login are built (`make web`, [Lab 04](docs/labs/04-web-chat-and-input-screen.md)); the rest planned |
| `executor` | Jira, ServiceNow, Confluence, calendar, Slack announcements | **The only part that can** | Phase 3: built (`services/executor/`, `make executor`, dry-run by default; proven live in the sandboxes on 2026-12-16, [Lab 06](docs/labs/06-proposals-policy-and-executor.md); `make executor-watch` loops it live) |
| `approver` | Slack cards, reminders, clicks | Records decisions and notices only | Phase 3 slice 2: built (`services/approver/`, `make approver`; a person approves in Slack, the chat resumes with the outcome, [SPEC-008](docs/specs/SPEC-008-phase-3-slack-approval-and-resume.md)); live proof in Lab 07 |
| `web` | The chat app (Vite, React, assistant-ui; static files the gateway serves) | No | Phase 2: built, plain text only, strict CSP |
| Postgres + pgvector | Phase 1: components, dependencies, releases with their needs and events, Jira items, calendar windows. Phase 2: `audit_event`, `model_call`, and LangGraph's checkpoints in schema `agent`. Phase 3: `proposal`, `decision`, `execution`, `outcome`. Later: checks, notes index | Release history is written once, enforced by grants | Thirteen tables, built |
| Langfuse | LLM traces, prompt versions, eval scores | No (write-only from the agent) | Phase 2: traces built, Cloud Hobby (EU), metadata only ([Lab 03](docs/labs/03-hosted-pick-and-traces.md)); prompt versions and scores planned |
| Microsoft Foundry | Claude (hosted model, behind the router: only the chat pick, when `LLM_HOSTED_ROUTES=pick`); Foundry IQ knowledge base for policies and runbooks (Phase 2) | No | the deployment is parked by default ([ADR-0014](docs/adr/0014-azure-cost-guardrails.md)) |

Stack and conventions: [ADR-0002](docs/adr/0002-inherit-kavals-stack-and-conventions.md); the cloud
is Azure and the hosted model is Claude on Microsoft Foundry
([ADR-0012](docs/adr/0012-microsoft-foundry-and-azure.md)).
Architecture: [overview](docs/architecture/overview.md). What already exists:
[prior art](docs/prior-art.md).

## Status

| | |
|---|---|
| **Phase** | 0 (foundations, [SPEC-001](docs/specs/SPEC-001-phase-0-foundations.md)) and 1 (the release graph, local, [SPEC-002](docs/specs/SPEC-002-phase-1-release-graph.md), proved in [Lab 01](docs/labs/01-release-graph.md)) are done. Phase 2, the read-only chat agent, is built: its four slices ([SPEC-003](docs/specs/SPEC-003-phase-2-chat-answers-safely.md), proved in [Lab 02](docs/labs/02-chat-answers.md); [SPEC-004](docs/specs/SPEC-004-phase-2-hosted-pick-and-tracing.md), proved in [Lab 03](docs/labs/03-hosted-pick-and-traces.md); [SPEC-005](docs/specs/SPEC-005-phase-2-web-chat-and-input-screen.md), a web chat behind an Entra login with an input screen, proved in [Lab 04](docs/labs/04-web-chat-and-input-screen.md); [SPEC-006](docs/specs/SPEC-006-phase-2-servicenow-read-and-foundry-iq.md), ServiceNow change read and Foundry IQ policies, proved in [Lab 05](docs/labs/05-servicenow-and-foundry-iq.md)) ([ROADMAP](ROADMAP.md)) |
| **Decided** | Name Thalam, key `THL`; budget at most ₹1,500 a month, the model ₹1,000 (ADR-0013); local + hosted model router, hosted on Claude in Microsoft Foundry; Azure, not AWS (ADR-0012); web chat + Slack; Jira Cloud and ServiceNow PDI sandboxes |
| **Running cost** | About ₹1 so far: Phases 1 and 2 run on the laptop; the hosted pick's live proof cost about a rupee of Claude tokens. The Claude deployment is parked by default ([ADR-0014](docs/adr/0014-azure-cost-guardrails.md)) |

## Repository map

What exists today. A phase creates its own folders when it builds them.

| Path | What lives there |
|---|---|
| `services/collector/` | `thalam_collector`: reads the company folder, checks every file, loads Postgres (`make load`) |
| `services/shared/` | `thalam_shared`: the table models, one engine per database role, the graph queries, the graph reader and `make ask` |
| `services/agent/` | `thalam_agent`: the read-only chat agent (`make chat`): pick, run, phrase, the Jira reader, the input screen and output guard, the audit trail |
| `services/executor/` | `thalam_executor`: the only code that writes to Jira and ServiceNow (`make executor`, dry-run by default): the gate, the two writers, idempotent per step |
| `policy/` | `policy.rego` and its Rego tests: the one action policy, `ask` or `never` (`make policy-test`) |
| `services/gateway/` | `thalam_gateway`: the web chat's API (`make web`): Entra sign-in, sessions, limits, the streamed answer, and the built page |
| `web/` | The chat page: Vite, React and assistant-ui, built to `web/dist` (`make web-build`, `make web-test`) |
| `migrations/` | Alembic: migration 0001, the seven release-graph tables; 0002, `audit_event` and the schema for the agent's checkpoints; 0003, `model_call`; 0004, the screen's verdicts on `audit_event`; 0005, `proposal`, `decision`, `execution` and `outcome` |
| `evals/company/` | The fixture company (SPEC-002): a Backstage catalog, release manifests, Jira-shaped files and a calendar |
| `evals/chat/` | The chat agent's evals (`make evals`): 29 golden questions, 14 injection cases, and the text planted in the sandbox Jira |
| `evals/screen/` | The input screen's evals: 20 attacks and 20 benign questions, 20 personal-data cases, 20 on-topic and 20 off-topic questions |
| `infra/` | Terraform modules and environments: the Azure cost guardrails |
| `scripts/` | `dev/`, `ops/`, `tracking/` |
| `docs/` | ADRs, specs (AI-DLC, [ADR-0010](docs/adr/0010-ai-dlc-spec-driven-workflow.md)), labs, runbooks, journal, architecture, cost |
| `blueprint/` | The Melam method's record of this repository: the as-is architecture, frozen contracts K1–K11, change records and work packages |
| `.github/` | CI and CodeQL workflows, Dependabot, the ruleset for `main` |
| top level | `compose.yaml` (Postgres, `make db-up`), `Makefile` (`make help`), `alembic.ini`, `pyproject.toml` with `uv.lock`, `.env.example`, `melam.toml` |

Planned, not created yet: `deploy/`.
