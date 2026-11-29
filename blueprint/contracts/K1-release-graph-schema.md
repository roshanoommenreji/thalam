# K1: release-graph schema (Postgres, migration 0001)

> **Live: frozen from day one.** Approved at G-truth (PR #26). Provider: C02 `release-store`. Source of truth
> is `migrations/versions/0001_release_graph.py`; `services/shared/thalam_shared/models.py` must
> match it, and CI proves that (`alembic check`, `test_the_check_constraints_and_the_models_agree`).
> Confidence: high. Read from the code on `origin/main` 2829a63; no database was opened.

Seven tables. Naming convention: `pk_<table>`, `uq_<table>_<cols>`, `fk_<table>_<col>_<ref>`,
`ck_<table>_<name>`. No foreign key cascades. Revision `0001`, `down_revision = None`.

| Table | Kind | Columns (all NOT NULL unless marked `?`) |
|---|---|---|
| `component` | mirror | `id` pk int; `name` text unique; `owner` text; `type` text; `lifecycle` text; `description` text (untrusted, capped 1,000); `retired_at` timestamptz `?` |
| `dependency` | mirror | `src_id` fk component pk; `dst_id` fk component pk; check `not_self`: `src_id <> dst_id` |
| `release` | written once | `id` pk; `component_id` fk; `version` text; `jira_version_id` text `?`; `created_at` timestamptz default `now()`; unique (`component_id`, `version`); check `version`: `version ~ '^[0-9]+\.[0-9]+\.[0-9]+$'` |
| `release_need` | written once | `id` pk; `release_id` fk; `component_id` fk; `spec` text (a version range such as `>=1.8.0,<2`); unique (`release_id`, `component_id`) |
| `release_event` | written once | `id` pk; `release_id` fk; `kind` text; `state` text `?`; `window_start` date `?`; `window_end` date `?`; `at` timestamptz; unique (`release_id`, `at`); checks `kind`, `state`, `shape`, `window` below |
| `release_item` | mirror | `id` pk; `release_id` fk; `jira_key` text; `summary` text (untrusted, capped 255); `status` text; unique (`release_id`, `jira_key`) |
| `calendar_window` | mirror | `id` pk; `name` text unique; `kind` text; `starts` date; `ends` date; checks `kind`: `kind IN ('freeze','blackout')`, `order`: `ends >= starts` |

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
   reaches a row, and is never printed by any CLI (CLAUDE.md rule 4).
5. Documented but **not** in the schema: `proposal`, `decision`, `execution`, `outcome`, `check`,
   `check_result`, `audit_event`, LangGraph checkpoint tables, and a version range on `dependency`
   (the range moved to `release_need`). See the drift report.

## Change rule

Any new table, column, constraint or state is a new Alembic revision and an ACR against this file.
Dropping or retyping anything is a major bump.
