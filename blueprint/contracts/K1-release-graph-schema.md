# K1: release-graph schema (Postgres, migrations 0001 to 0004)

> **Live: frozen from day one.** Approved at G-truth (PR #26); extended by ACR-004 (ARCH-2.1), ACR-005 (ARCH-2.2) and ACR-006 (ARCH-2.3). Provider:
> C02 `release-store`. Source of truth is `migrations/versions/0001_release_graph.py`,
> `0002_agent_state.py`, `0003_model_call.py` and `0004_audit_screen.py`; `services/shared/thalam_shared/models.py` must match them, and CI proves
> that (`alembic check`, `test_the_check_constraints_and_the_models_agree`). Confidence: high. Read
> from the code; no database was opened.

Nine tables, and a schema `agent`. Naming convention: `pk_<table>`, `uq_<table>_<cols>`,
`fk_<table>_<col>_<ref>`, `ck_<table>_<name>`. No foreign key cascades. Revision `0001` has
`down_revision = None` and makes the first seven tables; revision `0002` (`down_revision = '0001'`)
makes `audit_event` and the schema; revision `0003` (`down_revision = '0002'`) makes
`model_call`; revision `0004` (`down_revision = '0003'`) adds `audit_event.screen`.

| Table | Kind | Columns (all NOT NULL unless marked `?`) |
|---|---|---|
| `component` | mirror | `id` pk int; `name` text unique; `owner` text; `type` text; `lifecycle` text; `description` text (untrusted, capped 1,000); `retired_at` timestamptz `?` |
| `dependency` | mirror | `src_id` fk component pk; `dst_id` fk component pk; check `not_self`: `src_id <> dst_id` |
| `release` | written once | `id` pk; `component_id` fk; `version` text; `jira_version_id` text `?`; `created_at` timestamptz default `now()`; unique (`component_id`, `version`); check `version`: `version ~ '^[0-9]+\.[0-9]+\.[0-9]+$'` |
| `release_need` | written once | `id` pk; `release_id` fk; `component_id` fk; `spec` text (a version range such as `>=1.8.0,<2`); unique (`release_id`, `component_id`) |
| `release_event` | written once | `id` pk; `release_id` fk; `kind` text; `state` text `?`; `window_start` date `?`; `window_end` date `?`; `at` timestamptz; unique (`release_id`, `at`); checks `kind`, `state`, `shape`, `window` below |
| `release_item` | mirror | `id` pk; `release_id` fk; `jira_key` text; `summary` text (untrusted, capped 255); `status` text; unique (`release_id`, `jira_key`) |
| `calendar_window` | mirror | `id` pk; `name` text unique; `kind` text; `starts` date; `ends` date; checks `kind`: `kind IN ('freeze','blackout')`, `order`: `ends >= starts` |
| `audit_event` | append-only | `id` pk identity; `at` timestamptz default `now()`; `actor`, `thread`, `question` (flattened and capped before it is written), `lookup`, `component`, `version`, `outcome`, `verdict`, `model` text; `screen` text default `''` (the input screen's layer verdicts, names, scores and counts, never a value: `pii:ok email=1; injection:ok 0.00; topic:ok 0.76`; added by migration 0004, SPEC-005-R9); check `outcome`: `outcome IN ('answered','refused','unavailable')` |
| `model_call` | append-only | `id` pk identity; `at` timestamptz default `now()`; `thread`, `purpose`, `provider`, `model`, `detail` text; `tokens_in`, `tokens_out`, `latency_ms` int; `cost_usd` numeric(14,8); `outcome` text; checks `purpose`: `purpose IN ('pick','phrase')`, `provider`: `provider IN ('local','hosted')`, `outcome`: `outcome IN ('ok','failed','skipped')` |

`release_event` checks, exactly:
- `kind`: `kind IN ('state', 'replan')`
- `state`: `state IS NULL OR state IN (<the nine states of K4>)`
- `shape`: `(kind = 'state' AND state IS NOT NULL AND (state = 'planned') = (window_start IS NOT NULL)) OR (kind = 'replan' AND state IS NULL AND window_start IS NOT NULL)`
- `window`: `(window_start IS NULL) = (window_end IS NULL) AND (window_end IS NULL OR window_end >= window_start)`

## Rules that hold

1. **Mirrors** (`component`, `dependency`, `release_item`, `calendar_window`) are made to match the
   files on every load. A component that leaves the catalog gets `retired_at`; it is never deleted
   or renamed.
2. **Written once** (`release`, `release_need`, `release_event`): no UPDATE, no DELETE, ever. A state
   change or a re-plan is a new `release_event` row. Enforced by K2's grants, not by convention.
3. The nine state names live twice, in `lifecycle.STATES` and in the migration (a migration must not
   import app code). A test fails if the two drift.
4. Free text from catalogs and Jira (`description`, `summary`) is flattened and capped before it
   reaches a row, and is never printed by any CLI. `chat` also reads Jira's own text, but only to
   hand it, flattened, capped at 500 characters and labelled as data, to the model; it prints keys
   and plain-word statuses, never the text (CLAUDE.md rule 4, SPEC-003-R5 and R7).
5. **Append-only** (`audit_event`): the chat agent only `INSERT`s, one row per turn (SPEC-003-R11),
   and K2 gives it no `SELECT`, `UPDATE` or `DELETE` there. The owner could still change a row, so
   this is not tamper evidence.
   `model_call` is the same shape (SPEC-004-R1, R2): one row per model call, local or hosted, with
   tokens, cost and a reason from our own vocabulary (`parked`, `cap`, `rate limited`, and the
   like). It holds **no free text**: no question, no prompt, no reply. That is why K2 lets the agent
   read it back, which it may not do for `audit_event`: the cap sums `cost_usd` of this UTC month's
   hosted rows before every hosted call (SPEC-004-R6).
6. **Schema `agent`** holds LangGraph's three checkpoint tables (`checkpoints`, `checkpoint_blobs`,
   `checkpoint_writes`). The migration only creates the schema; `scripts/ops/db_roles.py` creates
   the tables with LangGraph's own setup, as the owner, so the agent never has `CREATE`.
7. Documented but **not** in the schema: `proposal`, `decision`, `execution`, `outcome`, `check`,
   `check_result`, and a version range on `dependency` (the range moved to `release_need`). See the
   drift report.

## Change rule

Any new table, column, constraint or state is a new Alembic revision and an ACR against this file.
Dropping or retyping anything is a major bump.
