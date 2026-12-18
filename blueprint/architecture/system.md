# Thalam: system architecture, as it is (draft for G-truth)

> Melam WP-20, Adopt by hand. Read-only discovery of `origin/main` 2829a63 (2026-11-28), 120 tracked
> files. This describes what the **code** does today. The pilot's own `docs/architecture/overview.md`
> and `architecture.toml` describe the whole planned product and are not changed. Data form of this
> page: `architecture.toml` (validated with Melam's K1 loader: 0 problems).

## What exists

Thalam's goal is a release-coordination agent. Today the repo holds **Phase 0 plus half of Phase 1**:
the foundations and the Azure cost fence, and the read side of a release graph. No agent, gateway,
guard layers, router, policy, proposals, executor, chat or Slack code exists. The only automated
writer is the brake runbook, and the only user is Roshan at a terminal.

| Id | Component | Owns (draft) | Confidence | What it is today |
|---|---|---|---|---|
| C01 | collector (reader half) | `services/collector/` | high | Hardened readers for the Backstage catalog, release manifests, Jira-shaped JSON and the calendar; every problem collected with file and field; `to_graph`. No loader yet. 7 source files, 4 test files, 1 import into `thalam_shared`. |
| C02 | release-store | `migrations/`, `alembic.ini`, `compose.yaml`, `services/conftest.py`, `thalam_shared/{models,db,env,lifecycle,__init__}.py`, their tests, `scripts/ops/db-roles.sql`, `scripts/ops/db_roles.py` | medium | Twenty-four tables (ARCH-2.9: `deployment`, `watch_run`, `watch_signal`; ARCH-2.1: `audit_event`; ARCH-2.2: `model_call`; ARCH-2.5: `proposal`, `decision`, `execution`, `outcome`; ARCH-2.6: `approval_notice`; ARCH-2.7: `check_run`, `check_result`, `release_evidence`; ARCH-2.8: `release_notes`, `release_note_line`, `release_note_cite`, `release_fact`), nine-state life cycle, one engine per role, settings by name, eight database roles (ARCH-2.9 added the watcher; ARCH-2.5 added the approver and the executor; ARCH-2.6 gave the approver its Slack grants; ARCH-2.7 added the checker; ARCH-2.8 added the noter). Split from `services/shared/` because `graph.py` is a different kind of thing. |
| C03 | graph-queries | `thalam_shared/graph.py`, `tests/test_graph.py` | high | Pure queries over one snapshot. 323 lines, imports only `lifecycle`. |
| C04 | repo-checks | `scripts/dev/` | high | Spec coverage, commit rules, sandbox checks, compose and budget-wiring tests. Stdlib only. |
| C05 | dashboard | `scripts/tracking/` | high | `dashboard.py` (1,503 lines) and `diagrams.py` generate `docs/dashboard.html`, which is gitignored. |
| C06 | azure-guardrails | `infra/`, nine files in `scripts/ops/` | high | Terraform, `guardrails.json`, policy JSON, the brake runbook, park, sweep and plan scripts. |
| C07 | ci-and-rules | `.github/`, `.gitleaks.toml`, `.claude/settings.json`, `.env.example`, `.gitattributes`, `.gitignore`, `Makefile`, `pyproject.toml`, `uv.lock` | **low** | The repo's plumbing. Nobody owns the Makefile or `.env.example` in practice: every story touches them. |
| C08 | chat-agent | `services/agent/`, `evals/chat/`, `scripts/dev/{jira_csv,jira_check}.py` | high | Added by ACR-004 (ARCH-2.1), SPEC-003. The read-only chat agent: pick, run, phrase; runs as `thalam_agent`; Jira read with the read token only; an audit row per turn. ARCH-2.2 (ACR-005, SPEC-004) adds the router (only the pick may go to Claude on Foundry, off by default, capped in code), a `model_call` row per model call, and one trace per turn to Langfuse with no free text. `make chat`, `make evals`, `make jira-csv`, `make jira-check`. Its `evals` job is the sixth required check. |

Not a component: `docs/` (31 files), `README.md`, `ROADMAP.md`, `CLAUDE.md`. They are the project's
own documentation and Definition of Done, kept as they are (Adopt rule: the project keeps its own
docs and DoD unless Roshan switches them).

## Code map: imports

Only five import edges cross a folder boundary, all inside the Python packages:

```
services/collector (C01) ──▶ thalam_shared.graph (C03)      to_graph builds a Graph
services/collector (C01) ──▶ thalam_shared.lifecycle (C02)  states, allowed moves, Event
thalam_shared.graph (C03) ──▶ thalam_shared.lifecycle (C02) NOT_IN_FLIGHT
migrations/env.py (C02) ───▶ thalam_shared.{db,models}      same component
scripts/ops/db_roles.py (C02) ─▶ thalam_shared.{db,env}      same component
scripts/tracking (C05) ────▶ scripts/dev/spec_coverage.py (C04), scripts/ops/azure_cli.py (C06)
services/conftest.py ──────▶ scripts/ops/db_roles.py        a test fixture reaches into scripts/
```

Two cross-folder couplings worth knowing: `scripts/tracking` imports from two other script folders
through a `pythonpath` list in `pyproject.toml`, and the shared test fixture `conftest.py` imports
`scripts/ops/db_roles.py` to build the roles. Nothing in `services/` imports anything from `scripts/`
at run time; there is no import cycle.

## Code map: git hotspots (180 days = the whole history, 48 commits, 2026-11-18 to 2026-11-28)

The repo is ten days old, so "hotspot" means "what every story touches". Most-changed files: `.env.example`
(10), SPEC-001 and its plan (10 each), `docs/labs/00-foundations.md` (10), `ROADMAP.md` (8), `Makefile` (7),
`scripts/dev/test_spec_coverage.py` and `test_check_sandboxes.py` (7), `.github/workflows/ci.yml` (6),
`CLAUDE.md` (6). Of 48 commits, **32 touch docs and 8 touch only docs** (17%); the average commit touches
5.8 files. That is Kaval's paperwork pattern, on a smaller scale.

Files that change together (score = joint commits / commits of the rarer file, min 3 joint):
- test and code pairs at 1.00 or 0.80: `check_sandboxes.py` with its test, `check_commits.py` with its test,
  `spec_coverage.py` with its test, `services/shared/tests/` with `thalam_shared/` (5 of 5).
- `ROADMAP.md` with `CLAUDE.md`, the specs, the plans and the journal (0.6 to 0.9): the Definition of Done
  makes every story edit several documents.
- `.env.example` with `Makefile`, `ci.yml`, `README.md` and the sandbox script (0.4 to 0.75): a new
  setting touches four places.

The clustering the LLD proposes (merge folders that co-change at 0.5 or more) would merge `docs/`,
`ROADMAP.md`, `CLAUDE.md` and `.env.example` into one blob. That is the documentation process, not a
component, so this draft leaves them unowned on purpose and flags it for Roshan.

## Documented but absent from the code

Since ARCH-2.1 the chat graph of `agent` and the `evals/chat/` folder exist (C08). Still absent: the
other graphs, `guard` layers, `gateway` and web chat, `proposals`, OPA `policy/`,
`executor`, Slack approval, Foundry IQ, the Kaval link, Prometheus, ServiceNow and Jira
collectors, and the `policy/` folder. They are planned in later phases and are not in
`architecture.toml` here. The drift report ranks what matters.

## In flight

SPEC-002 Tasks 8 to 12 (THL-35 to THL-39) are not started. The THL-32 fix (PR 25) and the two Dependabot PRs
(22, 23) are merged. The baseline is `main` at a44ef79; `graph.py` was re-read after PR 25. See `../as-is/adopt-log.md`.
