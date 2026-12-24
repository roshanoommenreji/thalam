# ACR-019: alerts on the app, a purge role and `make retention` (SPEC-019)

| Field | Value |
|---|---|
| Kind | major; a role is added, and the approver gains a narrow read of the audit trail |
| Version | ARCH-2.15 → ARCH-2.16 |
| Affects | K2, K3, K9, `blueprint/BASELINE.lock` |
| Impact | one role (`thalam_purger`), one table (`alert_state`), one column (`audit_event.ms`), one setting group (`ALERT_*`, `RETENTION_*`), one secret (`THALAM_PURGER_PASSWORD`), one make target (`retention`), one chart CronJob. No Azure resource, no cost |
| Status | approved (Roshan, 2026-12-24, with SPEC-019) |

## Why

Nothing watched the app, and nothing deleted a row: a chat question, which can hold a person's
words, was kept for ever. See [ADR-0033](../../docs/adr/0033-phase-8-app-alerts-and-data-retention.md).

## Change

1. **K2:** `thalam_purger` is the ninth role. It may replace `audit_event.question`, delete from the named
   tables and read the few columns it needs. The approver may read five columns of `audit_event` (not
   the question, actor or thread) and keep its own `alert_state` rows.
2. **K3:** `THALAM_PURGER_PASSWORD`, `ALERT_*` (six) and `RETENTION_*` (two).
3. **K9:** `make retention`, a dry run. `make staging-run JOB=retention` needs no component or version.
4. **Code:** the alert loop (`thalam_approver/alerts.py`), the purge (`thalam_shared/retention.py`),
   a CronJob in the chart, and a purge before every dump and after every restore.

## What does not change

Rule 3: the agent gains no write access; the purge role is not the agent's, the executor's or the
approver's. Rule 4: an alert message holds numbers only. Every existing grant is as it was, and the
grant tests still name every table's grants exactly.

## Rollback

Drop the role, the CronJob and `alert_state`; migration 0010 downgrades. Rows already purged do not come
back (that is the point); a dump from before holds them.
