# SPEC-019 — Alerting on the app, and how long the data is kept

- **Status:** Built (R1 to R11 proved; live checks 2026-12-24)
- **Roadmap phase / Jira:** Phase 8 (slice C of four) · Jira key to be created
- **Approved by / date:** Roshan, 2026-12-24

> One page. `CLAUDE.md` wins over anything written here.
> Slices: A [SPEC-017](SPEC-017-phase-8-sessions-and-abuse-limits.md) and B
> [SPEC-018](SPEC-018-phase-8-context-and-input-output-security.md) (both Built), **C this one**, D the
> threat model, red-team pass and access review (SPEC-020, last).

## Intent

Roshan needs to hear when the chat is failing, being refused, or slow, without watching it, and to say
how long chat text and audit rows live and have that enforced. Today the only alerts are on cost
(Azure budgets and the brake). Nothing watches the app itself, and nothing ever deletes a row: the chat
question text sits in `audit_event` for ever, and it can hold a person's words.

## Out of scope

- A metrics stack (Prometheus and Alertmanager, Grafana) for the app: one VM, ₹14 an hour, and the
  audit rows already hold what these alerts need. Revisit with replicas (FS-6).
- Paging, on-call rotas, escalation to a second person: one user, one channel.
- Deleting proposals, decisions and executions: they are the evidence that a release was approved and
  stay for the retention below, not shorter.
- A right-to-erasure request flow for a named person (note in the access review, spec D).
- New alerts on cost: ADR-0014 owns those.

## Numbers

Window 15 minutes, evaluated every 5. Rules (each needs at least 5 turns in the window, so one bad turn
never alerts): **failure** more than 20 % of turns end `unavailable` or error; **refusals** more than
50 % of turns refused by the screen (an attack or a loop, or a broken screen); **dropped** more than
50 % of summaries dropped by the reply check; **slow** the 95th percentile of a turn above 90 seconds
(a CPU model is slow; the line is high on purpose). Retention (all settings): chat question text and
chat state 30 days; audit rows, proposals, decisions, executions 365 days. Volume: tens of rows a day.
Cost: none (no new resource; the approver process gains a loop).

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Where do alerts go? | The existing Slack approvals channel, by the approver, which already holds `chat:write`. A new channel would need a Slack app change (default) | 2026-12-24 |
| 2 | Build a metrics stack? | No: read the audit rows (default) | 2026-12-24 |
| 3 | How long is the question text kept? | 30 days, then replaced by a marker; the row stays (default) | 2026-12-24 |
| 4 | How long are proposals, decisions, executions and audit rows kept? | 365 days (default) | 2026-12-24 |
| 5 | Does the purge run unattended? | Yes, a daily job with its own database role that can touch only those columns and tables; it writes one audit row of counts; `make retention` is a dry run that prints counts (default) | 2026-12-24 |
| 6 | Does the VM's 6-hour life matter? | The database is saved and restored (SPEC-016), so a restore must not bring back purged text: the purge runs again on the first start and `staging-down` saves the post-purge dump (default) | 2026-12-24 |

## Requirements

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-019-R1 | Each audit row records how long the turn took (`ms`); the column is added by a migration and old rows read as unknown | `services/shared/tests/test_audit_ms.py::test_a_turn_records_its_duration` |
| SPEC-019-R2 | A pure rule check over the last 15 minutes of audit rows returns the rules that fire: failure, refusals, dropped, slow, each with at least 5 turns in the window | `services/approver/tests/test_alert_rules.py::test_each_rule_fires_only_above_its_line_and_with_enough_turns` |
| SPEC-019-R3 | An alert is posted once when a rule starts to fire, once when it clears, and not again in between (state kept in the database, so a restart does not repeat it) | `services/approver/tests/test_alert_loop.py::test_one_message_per_episode_across_a_restart` |
| SPEC-019-R4 | An alert message holds the rule, the numbers and the window, and no question text, name or identifier of a person | `services/approver/tests/test_alert_loop.py::test_the_message_holds_numbers_and_no_personal_text` |
| SPEC-019-R5 | The alert loop only reads audit rows and writes its own state row; a failed Slack post is retried next round and logged, never raised into the approvals loop | `services/approver/tests/test_alert_loop.py::test_a_slack_failure_does_not_stop_approvals` |
| SPEC-019-R6 | The purge replaces chat question text and deletes chat state older than the setting, and deletes audit, proposal, decision and execution rows older than theirs, in one transaction per table; younger rows are untouched | `services/shared/tests/test_retention.py::test_old_text_is_purged_and_young_rows_stay` |
| SPEC-019-R7 | The purge has its own database role that can update the question column and delete from only the named tables; the agent's read-only role and the executor's role gain nothing | `services/shared/tests/test_retention.py::test_the_purge_role_is_narrow` |
| SPEC-019-R8 | `make retention` is a dry run that prints counts and changes nothing; the job writes one audit row of counts when it purges | `services/shared/tests/test_retention.py::test_dry_run_changes_nothing_and_a_real_run_leaves_one_audit_row` |
| SPEC-019-R9 | A restore of a dump older than the retention is purged again by the next run, and a dump taken after a purge holds no purged text | `scripts/ops/test_restore_purge.py::test_a_restore_is_purged_again` |
| SPEC-019-R10 | On the staging VM: a burst of refused questions (a loop of injection text) raises the refusals alert in Slack once, and clears it when the burst ends | live: `docs/labs/18-app-alerting-and-retention.md` |
| SPEC-019-R11 | On the staging VM: the purge job runs, and a seeded old question is replaced while a young one stays | live: `docs/labs/18-app-alerting-and-retention.md` |

## Failure and safety

- **Down or wrong:** a broken alert loop means silence, so the loop writes a heartbeat row each round and
  `staging-verify` fails if it is older than 15 minutes. A false alert costs a glance; the numbers in
  the message say why. Turned off by setting the rules' lines to values that never trip, in `.env`.
- **The purge is destructive:** it is dry-run by default in `make`, the job's role can touch only named
  columns and tables, young rows are proved untouched, and the dump taken on `staging-down` is the
  safety copy before a VM goes (SPEC-016). Setting a retention to 0 is refused.
- **Non-negotiables:** rule 3: the alert loop reads and writes only its own state and posts to Slack
  as the approver already does; the agent gains nothing. Rule 4: a message carries numbers only, so
  text from a person cannot ride into Slack. Rule 6: no new secrets or addresses.
- **Honest limit:** alerts come from the app's own rows, so a dead gateway (no rows) raises nothing; the
  existing health probe and the watch cover "down", and spec D lists it.

## Done when

The Phase 8 lines for alerting on the app and for audit and data retention are ticked in `ROADMAP.md`; R1
to R9 pass in CI; R10 and R11 are recorded in Lab 18; ADR, journal, README and dashboard are updated.

## Measured (filled in at the end)

Hours · pages reviewed · defects after merge · tokens used · did the spec catch anything the old way
would have missed?
