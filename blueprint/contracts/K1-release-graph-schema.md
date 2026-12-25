# K1: release-graph schema (Postgres, migrations 0001 to 0011)

> **Live: frozen from day one.** Approved at G-truth (PR #26); extended by ACR-004 (ARCH-2.1), ACR-005 (ARCH-2.2), ACR-006 (ARCH-2.3), ACR-008 (ARCH-2.5), ACR-009 (ARCH-2.6), ACR-010 (ARCH-2.7) and ACR-011 (ARCH-2.8). Provider:
> C02 `release-store`. Source of truth is `migrations/versions/0001_release_graph.py`,
> `0002_agent_state.py`, `0003_model_call.py`, `0004_audit_screen.py`, `0005_proposals.py`, `0006_approval_notice.py`, `0007_readiness_gate.py` and `0008_release_notes.py`; `services/shared/thalam_shared/models.py` must match them, and CI proves
> that (`alembic check`, `test_the_check_constraints_and_the_models_agree`). Confidence: high. Read
> from the code; no database was opened.

Twenty-one tables, and a schema `agent`. Naming convention: `pk_<table>`, `uq_<table>_<cols>`,
`fk_<table>_<col>_<ref>`, `ck_<table>_<name>`. No foreign key cascades. Revision `0001` has
`down_revision = None` and makes the first seven tables; revision `0002` (`down_revision = '0001'`)
makes `audit_event` and the schema; revision `0003` (`down_revision = '0002'`) makes
`model_call`; revision `0004` (`down_revision = '0003'`) adds `audit_event.screen`; revision `0005` (`down_revision = '0004'`) makes `proposal`, `decision`, `execution` and `outcome`; revision `0006` (`down_revision = '0005'`) makes `approval_notice`; revision `0007` (`down_revision = '0006'`) makes `check_run`, `check_result` and `release_evidence` and widens `proposal` and `execution`.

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
| `proposal` | append-only | `id` pk identity; `at` timestamptz default `now()`; `kind` text; `component`, `version` text; `idempotency_key` text (`<component>@<version>`); `filed_by`, `thread` text; `policy_class` text; `reason` text (our own words, from the policy); `status` text; `check_run_id` int? fk `check_run` (ACR-010: the readiness run a go or no-go rests on); index `ix_proposal_idempotency_key` on (`idempotency_key`, `at`); checks `kind`: `kind IN ('release_records','release_go','release_no_go')`, `component`: `component ~ '^[a-z0-9-]{1,40}$'`, `version`: `version ~ '^[0-9]{1,9}[.][0-9]{1,9}[.][0-9]{1,9}$'`, `policy_class`: `policy_class IN ('ask','never')`, `status`: `status IN ('pending','refused')`, `class_status`: `(policy_class = 'never') = (status = 'refused')`, `check_run_id`: `(kind = 'release_records') = (check_run_id IS NULL)` (SPEC-007-R1, R4; SPEC-009-R1) |
| `decision` | append-only | `id` pk identity; `at`; `proposal_id` fk proposal, unique; `verdict` text; `decided_by` text; `reason` text; checks `verdict`: `verdict IN ('approve','deny')`, `reason`: `char_length(reason) <= 200` (SPEC-007-R1, R6) |
| `execution` | append-only | `id` pk identity; `at`; `proposal_id` fk proposal; `step` text; `result` text; `detail` text (our own vocabulary, never a response body); checks `step`: `step IN ('jira.create_version','servicenow.create_change','go.record')`, `result`: `result IN ('done','already_done','would_do','failed')` (SPEC-007-R1, R9) |
| `outcome` | append-only | `id` pk identity; `at`; `proposal_id` fk proposal, unique; `result` text; check `result`: `result IN ('done','partial','failed','denied','expired','refused')` (SPEC-007-R1, R7) |
| `approval_notice` | append-only | `id` pk identity; `at` timestamptz default `now()`; `proposal_id` fk proposal; `kind` text; `channel` text; `message_ts` text; unique `(proposal_id, kind)`; checks `kind`: `kind IN ('card','reminder','escalation','expired','final')`, `channel`: `channel ~ '^[A-Z0-9]{1,20}$'`, `message_ts`: `message_ts ~ '^[0-9]{1,12}[.][0-9]{1,8}$'`. What the Slack approver has already said about a proposal, written only after Slack accepted the message, so a restart never repeats a card or a reminder (SPEC-008-R1) |
| `check_run` | append-only | `id` pk identity; `at` timestamptz default `now()`; `release_id` fk release; `verdict` text; `source` text; `requested_by` text; index `ix_check_run_release_id` on (`release_id`, `at`); checks `verdict`: `verdict IN ('go','no-go')`, `source`: `source IN ('seeded','live')`. One run of the readiness gate for one release. Named `check_run` because `check` is a reserved word in SQL (SPEC-009-R1) |
| `check_result` | append-only | `id` pk identity; `check_run_id` fk check_run; `name` text; `severity` text; `result` text; `reason` text; `evidence` text (a pointer, never prose); unique `(check_run_id, name)`; checks `name`: one of the twelve check names, `severity`: `severity IN ('blocking','advisory')`, `result`: `result IN ('pass','fail','unknown')`, `reason`: `reason ~ '^[a-z_]{1,40}$'`, `evidence`: `evidence ~ '^[A-Za-z0-9._@:#-]{0,60}$'`. One row per check per run (SPEC-009-R1) |
| `release_evidence` | append-only | `id` pk identity; `at`; `release_id` fk release; `kind` text; `value` text; `ref` text; checks `kind`: `kind IN ('ci','scan','image','sbom','rollback')`, `value`: `value ~ '^[a-z0-9_.-]{1,40}$'`, `ref`: the same pointer pattern. The seeded CI, scan, image, SBOM and rollback-plan evidence, until a real adapter replaces it (SPEC-009-R3) |
| `release_fact` | append-only | `id` pk identity; `at`; `release_id` fk release; `kind` text; `ref` text; `title` text (untrusted, capped); `status` text; `internal` boolean; index `ix_release_fact_release_id` on (`release_id`, `ref`); checks `kind`: `kind IN ('pr')`, `ref`: `ref ~ '^[a-z0-9-]+#[0-9]+$'`, `title`: `length(title) <= 120`, `status`: `status IN ('merged')`. The seeded merged pull requests behind a release; a real Git adapter replaces them (SPEC-010-R9) |
| `release_notes` | append-only | `id` pk identity; `at`; `release_id` fk release; `source_jira` text; `source_prs` text; `drafted_by` text; `lines_total` int; `lines_fallback` int; `requested_by` text; index `ix_release_notes_release_id` on (`release_id`, `at`); checks `source_jira IN ('live','stored','none')`, `source_prs IN ('seeded','none')`, `drafted_by IN ('model','template')`, `counts`: `lines_total >= 0 AND lines_fallback >= 0 AND lines_fallback <= lines_total`. One draft of a release's notes; a new draft is a new row (SPEC-010-R9) |
| `release_note_line` | append-only | `id` pk identity; `notes_id` fk release_notes; `audience` text; `position` int; `text` text; `fallback` boolean; unique `(notes_id, audience, position)`; checks `audience IN ('engineering','customer','cab')`, `text`: `length(text) BETWEEN 1 AND 400` |
| `release_note_cite` | append-only | `id` pk identity; `line_id` fk release_note_line; `fact_id` text; unique `(line_id, fact_id)`; check `fact_id`: `fact_id ~ '^(jira:[A-Z][A-Z0-9]+-[0-9]+\|pr:[a-z0-9-]+#[0-9]+\|check:([0-9]+\|none))$'`: a line cites a Jira issue, a pull request or a readiness run (`check:none` means none was found). The pattern is why no uncited line can be explained away (SPEC-010-R4, R9) |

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
7. **The proposal chain** (`proposal` → `decision` → `execution` → `outcome`, SPEC-007) is append-only
   and holds **no free text from outside**: `component` and `version` are validated in code and again by
   the CHECKs above, and every other column is a name from our own vocabulary or a person's id.
   The agent files a proposal (`INSERT`); the approver writes a decision; the executor writes one
   `execution` row per step and one `outcome`. Nothing is ever updated or deleted, so "open" is
   derived: a proposal with no decision and not expired. Expiry reads the database clock.
   `proposal` has no unique index on the key: a duplicate within the open window is stopped by the
   agent under an advisory lock (SPEC-007-R3), and a unique index would also block a legitimate
   re-proposal once an earlier one has finished.
8. Documented but **not** in the schema: `check`, `check_result`, and a version range on
   `dependency` (the range moved to `release_need`). See the drift report.

## Change rule

Any new table, column, constraint or state is a new Alembic revision and an ACR against this file.
Dropping or retyping anything is a major bump.

Revision `0008` (`down_revision = '0007'`) makes `release_fact`, `release_notes`, `release_note_line` and `release_note_cite`: four append-only tables for release notes (SPEC-010). No existing table changes.

Revision `0009` (`down_revision = '0008'`, ACR-012, SPEC-011):

- New, append-only: `deployment` (`id`, `at`, `release_id` fk, `deployed_by`), `watch_run` (`id`, `at`,
  `deployment_id` fk, `verdict` in `healthy`/`degraded`/`unknown`, `window_minutes` 2 to 1440) and
  `watch_signal` (`id`, `watch_run_id` fk, `name` in `errors`/`latency`/`traffic`/`saturation`,
  `baseline` and `observed` double `?`, `result` in `pass`/`fail`/`unknown`, unique per run and name).
- `release_event.source`: `files` (default) or `runtime`. `make load` compares only `files` rows, so a
  deployment does not make the next load fail.
- `proposal.watch_run_id` fk `?`, set exactly for the kinds `release_close` and `release_close_issues`;
  `check_run_id` is now set exactly for `release_go` and `release_no_go`.
- `execution.step` also accepts `jira.release_version`, `servicenow.close_change` and
  `rollback.recommend`. Twenty-four tables.

Revision `0011` (`down_revision = '0010'`, ACR-022, SPEC-023):

- `proposal.notes_id` fk `release_notes` `?` and `proposal.notes_hash` text `?` (64 lowercase hex, check `notes_hash_shape`), both set exactly for the kind `publish_notes` (checks `notes_id` and `notes_hash`). The hash is of the draft's customer lines, so the executor can refuse a draft that changed after approval.
- `proposal.kind` also accepts `publish_notes`; `execution.step` also accepts `jira.publish_notes`. No new table: twenty-five tables, as before.
