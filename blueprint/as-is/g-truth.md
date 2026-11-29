# G-truth card: Thalam as it is (one page, about 15 minutes)

Roshan: answer yes or no, or edit the line in the PR. Your merge passes G-truth. Source: `origin/main`
2829a63, read-only. PR 25 (the THL-32 fix) merged while the draft was written. The branch is rebased onto 070b1aa and `graph.py` was re-read after it. Nothing in Azure, Jira, GitHub settings or `.env` was read.

## 1. Components (is this the right cut?)

| # | Question | `owns` | Confidence |
|---|---|---|---|
| C01 | Is `services/collector/` one component, the reader half of the loader? | `services/collector/` | high |
| C02 | Are the schema, roles, settings and life cycle one component (`release-store`), separate from the queries? | `migrations/`, `alembic.ini`, `compose.yaml`, `thalam_shared/{models,db,env,lifecycle}.py`, `scripts/ops/db-roles.sql`, `db_roles.py`, their tests | medium |
| C03 | Is `thalam_shared/graph.py` its own component (`graph-queries`), with `graph_read.py` and `ask.py` joining it later? | `thalam_shared/graph.py`, `tests/test_graph.py` | high |
| C04 | Is `scripts/dev/` one component of repo checks? | `scripts/dev/` | high |
| C05 | Is `scripts/tracking/` (the dashboard) its own component? | `scripts/tracking/` | high |
| C06 | Is Azure (`infra/` plus nine `scripts/ops/` files) one component? | `infra/`, `scripts/ops/{az_fakes,azure_cli,azure_sweep,foundry_park,tf}.py`, tests | high |
| C07 | Should `.github/`, `Makefile`, `pyproject.toml`, `uv.lock` and `.env.example` be one "plumbing" component, even though every story edits them? | those files | **low** |
| - | Should `docs/`, `ROADMAP.md`, `CLAUDE.md` and `README.md` stay outside the components, as the project's own documentation and DoD? | none | medium |

## 2. Live contracts to freeze from day one (`contracts/`)

K1 schema (7 tables) · K2 database roles and grants · K3 settings names · K4 life cycle · K5 catalog files ·
K6 company files · K9 make targets · K10 repo gates (5 required checks, commit rules, the `covers` table) ·
K11 Azure guardrails. **Two need your call:** are the Python APIs K7 (collector) and K8 (graph queries)
contracts, or only internal code? K8 matches `graph.py` as of PR 25.

## 3. The three biggest drift items (`drift-report.md`)

1. **Most of the documented system has no code**: `architecture.toml` has 27 system nodes; two have code
   (collector reader, release graph). The architecture files read as built. Keep planned parts out of the baseline?
2. **Every story edits the same unowned files** (`.env.example`, `Makefile`, `ROADMAP.md`, `CLAUDE.md`): lanes would
   collide, so the plan serialises WP-02 and WP-05.
3. **Documents cite files that do not exist** (`evals/company/`, ADR-0015, Lab 01, `load.py`, `ask.py`) and
   `overview.md` lists tables the schema lacks. Mostly Task 12's job, but the baseline must not freeze them.
   (Closed while I worked: the THL-32 fix, PR 25.)

## 4. In flight (imported, not duplicated)

- THL-35 to THL-39 (plan Tasks 8 to 12), not started: **WP-02** to **WP-07**. The THL-32 fix is merged (PR 25), so
  WP-01 is gone from the plan.
- Merged and not repeated: plan Tasks 1 to 7 (THL-28 to THL-34, PRs 16 to 21 and 24).
- Open PRs 22 and 23 (Dependabot, CodeQL action and `uv.lock`): outside Phase 1, left alone. Nine merged
  feat and docs branches were left on origin. Jira was not read; `docs/jira-stories.json` is not committed.

## 5. Characterisation tests come first (`characterisation.md`)

**WP-08:** K4 life-cycle test (none exists), K1 CHECK behaviour, K2 exact grants, and the K3, K9, K10 name-list tests.
New test files only. WP-02, the first code that writes to Postgres, waits for it.

## 6. Decisions I need from you

- Merge rule: Melam makes you the merger of every PR; the SPEC-002 plan lets Claude merge once checks are green.
  Switch, or keep the pilot's rule for Phase 1?
- Tier: `lean` (4-item DoD) or `course` (the pilot's 10-item DoD teaches, so `course` fits)?
- One architecture file or two: keep `docs/architecture/architecture.toml` for the dashboard as is, with the baseline copy in `blueprint/`?
