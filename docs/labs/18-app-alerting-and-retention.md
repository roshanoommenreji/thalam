# Lab 18: alerts on the app, and data that is purged on a clock

> **Status 2026-12-24:** SPEC-019-R1 to R9 are proved by tests that need a database but no VM (CI runs
> them). R10 and R11 are proved live on the staging VM; see "Live checks on the VM".

What this proves: the chat's own behaviour raises an alert in Slack once per episode, with numbers and
no one's words; and old question text, chat state, audit rows and proposals are removed on a clock, by a
role that can do nothing else, including after a restore.
[SPEC-019](../specs/SPEC-019-phase-8-app-alerting-audit-and-retention.md),
[ADR-0033](../adr/0033-phase-8-app-alerts-and-data-retention.md).

## Run it (no VM)

```
make db-up && make migrate && make db-roles
uv run pytest -q services/approver/tests/test_alert_rules.py services/approver/tests/test_alert_loop.py \
  services/shared/tests/test_retention.py services/shared/tests/test_audit_ms.py scripts/ops/test_restore_purge.py
make retention          # a dry run: prints what a purge would do, changes nothing
```

`make db-roles` needs `THALAM_PURGER_PASSWORD` in `.env` (see `.env.example`).

## The numbers (change them in `.env`)

| Rule | Fires when | Setting |
|---|---|---|
| failure | more than 20 % of turns end with no answer | `ALERT_FAILURE_PERCENT` |
| refusals | more than 50 % refused by the input screen | `ALERT_REFUSAL_PERCENT` |
| dropped | more than 50 % of model summaries dropped | `ALERT_DROPPED_PERCENT` |
| slow | the slowest 5 % took more than 90 seconds | `ALERT_SLOW_SECONDS` |

Each needs `ALERT_MIN_TURNS` (5) turns in `ALERT_WINDOW_MINUTES` (15). Put a line where it never trips
(100, or a very long time) to turn a rule off. Retention: `RETENTION_TEXT_DAYS` (30) and
`RETENTION_RECORD_DAYS` (365).

## Live checks on the VM (SPEC-019-R10, R11)

Run 2026-12-24 on a fresh staging VM running the signed image of `2ee9a91` (digest pinned by #99).
`make vault-push`, `make staging-up`, `make staging-verify` (all checks, including "alerts running").

**SPEC-019-R11, the purge.** As the database owner, inserted two `audit_event` rows: one 40 days old, one new.
`make staging-run JOB=retention` printed `purged questions 1`; the old row's question was `[purged]`,
the young row's text stayed.

**SPEC-019-R10, the refusals alert.** Inserted six `audit_event` rows with `outcome = 'refused'` and a verdict
starting `blocked`. Rows were written directly, not through a signed-in chat, so this proves the alert
loop and its Slack post, not the screen that writes those rows (SPEC-005/018 prove that). Within one
5-minute round the approver logged `alert refusals: raised` (one message in Slack); a second round
with the burst still in the window sent nothing more; after the test rows were deleted the next round
logged `alert refusals: cleared`. The clear was caused by deleting the rows, not by the 15-minute
window ageing out.

**Two things the run found.**
- The heartbeat check in `staging-verify` always failed: its SQL used `$$...$$` quoting inside
  `sh -c`, and the container's shell turned `$$` into its process ID. Fixed (`\$\$`); unit tests
  fake the VM, so only a live run could show it.
- My own first test rows used the verdict `injection`; the rule counts only verdicts that start with
  `blocked`, so nothing fired until I corrected them.
- Network change: `STAGING_SSH_FROM` must be your current address; when the laptop moves network the
  SSH rule must follow (`make staging-up` again changes only that rule), and a new VM on a reused
  address needs the old `known_hosts` line removed (`ssh-keygen -R <ip>`).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `staging-verify` fails "alerts running" | The approver is not writing its heartbeat: read its log; usually Slack is not configured or the migration did not reach 0010. |
| `make retention` says Postgres is not reachable as `thalam_purger` | Run `make db-roles` with `THALAM_PURGER_PASSWORD` set. |
| `staging-up` stops fetching secrets | `THALAM_PURGER_PASSWORD` is not in the vault yet: run `make vault-push` first. |
| An alert never arrives | A rule needs 5 turns in the window; one bad turn is not an alert. |
