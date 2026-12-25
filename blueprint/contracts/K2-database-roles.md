# K2: database roles and grants

> **Live: frozen from day one.** Approved at G-truth (PR #26); `thalam_agent` added by ACR-004
> (ARCH-2.1), widened by ACR-005 (ARCH-2.2), given two more roles and a `proposal` grant by ACR-008 (ARCH-2.5), given the approver's Slack grants and the agent's `outcome` read by ACR-009 (ARCH-2.6), given a sixth role, `thalam_checker`, with read grants on the runs for the agent, approver and executor, by ACR-010 (ARCH-2.7), and given a seventh role, `thalam_noter`, with a read grant on the drafts for the agent, by ACR-011 (ARCH-2.8), and given an eighth role, `thalam_watcher`, with the executor's one `release_event` insert, by ACR-012 (ARCH-2.9), and given a ninth role, `thalam_purger`, and the approver's five audit columns and `alert_state`, by ACR-019 (ARCH-2.16). Provider: C02 `release-store`. Source: `scripts/ops/db-roles.sql` run as the owner by
> `scripts/ops/db_roles.py` (`make db-roles`, and CI's "database roles" step) after every
> `make migrate`. Confidence: high (read from the script and the grant tests; the grants were also
> exercised live by `make chat`, Lab 02). This is the pilot's rule 3 ("the agent never gets write
> access") pushed down into Postgres, so it is security-relevant: any change is high risk.

| Role | Login | Grants |
|---|---|---|
| owner (`POSTGRES_USER`) | yes | everything; used only by Alembic and `db_roles.py` |
| `thalam_reader` | yes, `default_transaction_read_only = on` | `SELECT` on every table in `public`; nothing else; no temp tables |
| `thalam_loader` | yes | see below |
| `thalam_agent` | yes | see below |
| `thalam_approver` | yes | see below |
| `thalam_executor` | yes | see below |
| `thalam_checker` | yes | see below |
| `thalam_noter` | yes | see below |
| `thalam_watcher` | yes | see below |
| `thalam_purger` | yes | see below |

`thalam_loader`, exactly:
- `component`: `SELECT`, `INSERT`, and `UPDATE (owner, type, lifecycle, description, retired_at)`. No
  `DELETE`, and no `UPDATE` of `name`.
- `dependency`: `SELECT`, `INSERT`, `DELETE`.
- `release_item`, `calendar_window`: `SELECT`, `INSERT`, `UPDATE`, `DELETE`.
- `release`, `release_need`, `release_event`: `SELECT`, `INSERT` only.
- `USAGE` on all sequences in `public`, except `audit_event_id_seq`, `model_call_id_seq` and the four
  sequences of the proposal tables (`proposal_id_seq`, `decision_id_seq`, `execution_id_seq`,
  `outcome_id_seq`) and `approval_notice_id_seq`, which it may not use. It has no access to `model_call` or to any of the four
  proposal tables at all.

`thalam_agent`, exactly (the chat agent, SPEC-003-R10):
- `SELECT` on `component`, `dependency`, `release`, `release_need`, `release_event`, `release_item`
  and `calendar_window`. It never writes the graph.
- `INSERT` on `audit_event`, and nothing else there: it cannot read audit rows back. No sequence
  grant is needed; an identity column is filled on the strength of `INSERT` alone.
- `INSERT` and `SELECT` on `model_call` (SPEC-004-R1), and nothing else there: no `UPDATE`, `DELETE` or
  `TRUNCATE`. This is the one table it may read back what it wrote, and it can because the rows
  hold numbers and names from our own vocabulary, no text from a person: the router's cap sums the
  month's hosted cost from it before every hosted call. `thalam_reader` reads it like every table in
  `public`.
- `USAGE` on schema `agent`, and `SELECT`, `INSERT`, `UPDATE` on `agent.checkpoints`,
  `agent.checkpoint_blobs` and `agent.checkpoint_writes`. No `DELETE`, no `CREATE`.
- `search_path = agent, public`. No temp tables.
- `SELECT` and `INSERT` on `proposal` (SPEC-007-R2), and nothing else among the four proposal
  tables: it files a proposal and reads proposals back to find an open duplicate. No `UPDATE`,
  `DELETE` or `TRUNCATE`. It cannot see `decision`, `execution` or `outcome`, so it can never learn
  or influence whether a proposal was approved.
- `SELECT` on `outcome` (ACR-009, SPEC-008-R9): the gateway's resumer reads which proposals have an
  outcome, to wake the chat thread that is paused on each. Read only: it cannot write an outcome, and
  it still cannot see a `decision` or an `execution`.

`thalam_approver`, exactly (the terminal approval, `make proposals` and `make decide`, SPEC-007-R6; and
the Slack approver, `make approver`, SPEC-008):
- `SELECT` on `proposal`, `outcome` and `execution` (the Slack card says what happened).
- `SELECT` and `INSERT` on `decision` and on `approval_notice` (ACR-009).
- `INSERT` on `audit_event`, and nothing else there (ACR-009): a refused click leaves a row, as a
  chat turn does, and it cannot read the trail back.
- Nothing else: it cannot write a proposal, an execution or an outcome, and cannot read the graph.

`thalam_executor`, exactly (`make executor`, the only component that writes outside, SPEC-007-R2):
- `SELECT` on `proposal` and `decision`, and on `component`, `dependency`, `release`,
  `release_need`, `release_event`, `release_item` and `calendar_window`: it re-evaluates the policy
  before every step with the graph as it is then (SPEC-007-R5).
- `SELECT` and `INSERT` on `execution` and `outcome`. It cannot write a proposal or a decision, so it
  cannot approve its own work, and it cannot write the graph.
- It holds no Jira or ServiceNow credential through Postgres; those are settings (K3).

`thalam_checker`, exactly (the readiness gate, `make check`, SPEC-009-R2):
- `SELECT` on `component`, `dependency`, `release`, `release_need`, `release_event`, `release_item`,
  `calendar_window` and `release_evidence`: it reads the graph, the calendar and the seeded evidence.
- `SELECT` and `INSERT` on `check_run` and `check_result`: it appends its own runs and nothing else.
- It cannot read a proposal, a decision, an execution, an outcome or the audit trail, and it holds no
  write credential for Jira or ServiceNow (it reads them with the agent's read-only settings, K3).

Added to existing roles by ACR-010 (all read-only on the runs, none can write one):
- `thalam_agent`: `SELECT` on `check_run` and `check_result`. The chat answers readiness questions from
  the stored runs and can start none.
- `thalam_approver`: `SELECT` on `check_run` and `check_result`. A go card cites the run, its age and its
  blocking failures.
- `thalam_executor`: `SELECT` on `check_run`. It asks the policy again with the run's verdict and age.
- `thalam_loader`: `SELECT` and `INSERT` on `release_evidence` (the seeder), and no sequence grant on
  `check_run_id_seq`, `check_result_id_seq` or `release_evidence_id_seq`.

`thalam_noter`, exactly (release notes and the calendar feed, `make notes` and `make calendar`, SPEC-010-R9):
- `SELECT` on `component`, `dependency`, `release`, `release_need`, `release_event`, `release_item`,
  `calendar_window`, `release_fact`, `check_run` and `check_result`: it reads the graph, the seeded pull
  requests and the stored readiness runs (the CAB summary cites the latest).
- `SELECT` and `INSERT` on `release_notes`, `release_note_line` and `release_note_cite`: it appends its
  own drafts and nothing else.
- It cannot read a proposal, a decision, an execution, an outcome, the audit trail or the evidence, and
  it holds no write credential for Jira or ServiceNow and no hosted-model key (it reads Jira with the
  agent's read-only settings and asks the local model, K3).

Added to existing roles by ACR-011:
- `thalam_agent`: `SELECT` on `release_notes`, `release_note_line` and `release_note_cite`. The chat reads
  the stored draft and can make none.
- `thalam_loader`: `SELECT` and `INSERT` on `release_fact` (the seeder), and no sequence grant on
  `release_notes_id_seq`, `release_note_line_id_seq`, `release_note_cite_id_seq` or `release_fact_id_seq`.

`thalam_watcher`, exactly (the post-release watch, `make watch`, SPEC-011-R12):
- `SELECT` on `component`, `dependency`, `release`, `release_need`, `release_event`, `release_item`,
  `calendar_window`, `deployment` and `outcome`.
- `SELECT` and `INSERT` on `watch_run`, `watch_signal` and `proposal`: it appends its own runs and files
  the close proposal, and nothing else. It cannot decide or execute one, cannot write the graph, and
  holds no write credential for Jira or ServiceNow.

Added to existing roles by ACR-012:
- `thalam_loader`: `SELECT` and `INSERT` on `deployment` (`make deploy`, the stand-in for CD).
- `thalam_agent`: `SELECT` on `deployment`, `watch_run` and `watch_signal`. No write.
- `thalam_approver`: `SELECT` on `watch_run` and `watch_signal` (the close card shows the numbers).
- `thalam_executor`: `SELECT` on `watch_run` (the policy is asked again), and `INSERT` on
  `release_event` with `USAGE` on `release_event_id_seq`, so it can record `released` after a healthy
  close. This is the first write the executor has on the release graph; it can append one kind of fact
  and cannot change or remove any.

No role can `UPDATE`, `DELETE` or `TRUNCATE` `deployment`, `watch_run` or `watch_signal`.

Added to an existing role by ACR-022 (SPEC-023):
- `thalam_executor`: `SELECT` on `release_notes` and `release_note_line`. It reads the draft a publish was approved for again at the moment of writing, to check its hash and age before the one Jira write. It still cannot write either table.

No role can `UPDATE`, `DELETE` or `TRUNCATE` any of the four proposal tables, `approval_notice`,
`check_run`, `check_result`, `release_evidence`, `release_fact`, `release_notes`, `release_note_line` or
`release_note_cite`, **except `thalam_purger`'s `DELETE` on the proposal chain after the retention period**
(below).

Added by ACR-019 (SPEC-019):
- `thalam_approver`: `SELECT` on only five columns of `audit_event`: `at`, `lookup`, `outcome`,
  `verdict` and `ms`. Never `question`, `actor` or `thread`, so the alert loop cannot put a person's
  words into Slack. And `SELECT`, `INSERT`, `UPDATE` on `alert_state`, its own memory of what it alerted.
- `thalam_purger`, exactly (the retention purge, `make retention` and the chart's daily CronJob, R7):
  - `audit_event`: `SELECT` on `at`, `actor`, `thread` and `question`; `UPDATE` on `question` only (it
    replaces the words with a marker); `DELETE`; and `INSERT`, for the one row of counts a purge leaves.
  - `proposal`: `SELECT` on `id` and `at`, and `DELETE`. `decision`, `execution`, `outcome` and
    `approval_notice`: `SELECT` on `proposal_id`, and `DELETE`. It cannot read a proposal's reason or a
    decision's words, and cannot insert or update any of them.
  - `agent.checkpoints`, `agent.checkpoint_blobs`, `agent.checkpoint_writes`: `SELECT` on `thread_id`,
    and `DELETE` (chat state past `RETENTION_TEXT_DAYS`).
  - Nothing else: not the graph, `model_call`, `alert_state` or any other table; no sequence.
- `thalam_loader`, `thalam_agent`, `thalam_executor`, `thalam_watcher`: nothing new.
## Rules that hold

1. None of the nine roles is superuser or holds `CREATEROLE`, `CREATEDB`, `BYPASSRLS`,
   `REPLICATION`, and none is a member of any role; the script raises if that is ever so.
2. `PUBLIC` loses `CONNECT` and `TEMPORARY` on the database; only the nine roles (and the owner) get `CONNECT`.
3. Passwords come from `THALAM_LOADER_PASSWORD`, `THALAM_READER_PASSWORD`, `THALAM_AGENT_PASSWORD`, `THALAM_APPROVER_PASSWORD`, `THALAM_EXECUTOR_PASSWORD`, `THALAM_CHECKER_PASSWORD`, `THALAM_NOTER_PASSWORD` and `THALAM_WATCHER_PASSWORD` (K3). The plaintext never
   leaves `db_roles.py`: a SCRAM-SHA-256 verifier is computed client-side and passed as a
   transaction-local setting. No statement text or password reaches an error or the server log.
4. The script is safe to repeat and takes an advisory lock (`hashtext('thalam.db_roles')`).
5. Exit codes of `db_roles.py`: 0 ready; 1 Postgres unreachable or a database error (one plain line,
   class and SQLSTATE, no traceback); 2 a password setting is missing. It also creates LangGraph's
   checkpoint tables in schema `agent` as the owner (K1 rule 6), so run it after every migrate.
6. A new table needs an explicit grant decision: `test_every_table_gets_a_grant_decision` fails otherwise.

## Change rule

Widening any grant, adding a role, or changing the verifier handling needs an ACR and Roshan's
review: it is the only thing that stops a bug in the loader from rewriting release history, and a
bug in the agent from writing anything but its own state.
