# ADR-0033 — Alerts read the app's own audit rows; a ninth role purges old data

- **Status:** Accepted (with SPEC-019, approved by Roshan 2026-12-24)
- **Date:** 2026-12-24
- **Deciders:** Roshan
- **Story:** THL-8 · [SPEC-019](../specs/SPEC-019-phase-8-app-alerting-audit-and-retention.md) · [ADR-0014](0014-azure-cost-guardrails.md) · [ADR-0005](0005-layered-guardrails.md)

## Context

The only alerts were on cost. Nothing told Roshan the chat was failing, being refused or slow, and
nothing ever deleted a row: a chat question, which can hold a person's words, stayed in `audit_event`
for ever.

## What real teams do

1. **A metrics stack** (Prometheus with Alertmanager, or Azure Monitor alert rules on Application Insights)
   with rules on rates and latency. The standard once there are replicas and an on-call rota.
2. **Alert from the application's own records**, a small loop with a window, a minimum sample and
   state so a rule pages once per episode. Common where one team runs one service.
3. **Retention as a scheduled job** under its own least-privilege role, with a dry run, and the
   restore path re-applying it (the usual miss: a backup restores what was deleted).

## Decision

1. **Option 2 for alerts, now.** The approver process, which already holds the Slack token, runs a loop
   every 5 minutes over a 15-minute window: failure above 20 %, refusals above 50 %, dropped summaries
   above 50 %, p95 above 90 seconds, each with at least 5 turns. One message when a rule starts, one
   when it clears, state in `alert_state` so a restart repeats nothing. Messages hold numbers, never text.
   Option 1 is revisited with replicas ([FS-6](../future-scope.md#fs-6--load-balancing-replicas-and-autoscaling)).
2. **A heartbeat row every round**, and `staging-verify` fails when it is older than 15 minutes. It is
   checked live but kept out of the pass record: `make promote` needs every name in a record, so a new
   name would have made every earlier record look incomplete. A wider rule, not a weaker one.
3. **The alert loop reads five columns of `audit_event`** (when, kind, outcome, verdict, duration) and
   nothing else. It cannot read the question, the actor or the thread, so a person's words cannot reach
   Slack from this code, by a bug or by an attack.
4. **Retention by a ninth role, `thalam_purger`.** It may replace the audit question, delete from the
   named tables and read the few columns it needs. No other role gains anything (K2). Chat text and
   chat state 30 days; audit rows, proposals, decisions, executions and outcomes 365. 0 is refused, and the
   record clock may not be shorter than the text clock.
5. **Question text is replaced by a marker, not the row deleted**, so the count of turns stays true for
   a year while the words go after 30 days.
6. **A restore is purged again, and a dump is taken after a purge.** A daily CronJob does the purge;
   because a staging VM lives six hours and may never see it fire, `staging-down` and `staging-restore`
   run it by hand from the same CronJob (same role, same secret).
7. **Chat state is judged by the audit trail:** a thread is old when its newest audit row is older than
   the text clock. A thread with no audit row is left alone.

## Consequences

- A dead gateway writes no rows, so it raises nothing here. The health probe and the watch cover
  "down"; spec D lists the gap.
- A false alert costs a glance; a line is moved in `.env` to turn a rule off.
- Deleting proposals after a year loses nothing needed to prove an approval in that year; a longer
  duty to keep evidence changes `RETENTION_RECORD_DAYS`.
- One more secret (`THALAM_PURGER_PASSWORD`) in the vault, so `make vault-push` runs before the next
  `staging-up`.
- No right-to-erasure flow for a named person: the access review (spec D) notes it.
