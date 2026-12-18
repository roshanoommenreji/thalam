# ACR-012: the post-release watch, three tables, an eighth role and four targets (SPEC-011)

| Field | Value |
|---|---|
| Kind | minor (additive), but it **widens K2** and **relaxes one policy rule**, so it is high risk and reviewed as such |
| Version | ARCH-2.8 → ARCH-2.9 |
| Affects | K1, K2, K3, K9, `docs/architecture/architecture.toml`, `blueprint/BASELINE.lock` |
| Impact | Three append-only tables, two new columns, one new role, three settings, four make targets, three new execution steps. No existing grant is removed |
| Status | approved (Roshan approved SPEC-011 on 2026-12-18, as written, including the freeze exemption in question 8); applied to the contracts and the lock on 2026-12-18, in SPEC-011's Task 9 |

## Why

A release is not over when it is deployed. Somebody has to watch it, decide whether it is healthy and
close its records; today that is memory and a dashboard. See [ADR-0024](../../docs/adr/0024-phase-6-post-release-watch.md).

## Change

1. **K1:** migration `0009` (tables `deployment`, `watch_run`, `watch_signal`; `release_event.source`;
   `proposal.watch_run_id`; two proposal kinds; three execution steps). Twenty-four tables.
2. **K2, the widening:** an eighth role, `thalam_watcher`; the executor gains `INSERT` on
   `release_event` and `USAGE` on its sequence; the loader `deployment`; the agent, approver and
   executor read the watch.
3. **K3:** `THALAM_WATCHER_PASSWORD`, `PROMETHEUS_URL`, `WATCH_WINDOW_MINUTES`.
4. **K9:** `fake-service`, `watch-up`, `deploy`, `watch`, making 50. None is on the `ask` list: they run
   on this laptop only and write only to the local database.
5. **Policy:** `jira.release_version`, `servicenow.close_change` and `rollback.recommend` are allowed
   inside a freeze or blackout window. A release already in production must be closable. Creating
   records and calling `go` are still refused then.
6. **Architecture:** components `watcher` and `metrics`, their edges and a `flow-watch` flow.

## What does not change

- **Rule 3.** The agent gains `SELECT` only. The watcher holds no write credential for Jira or
  ServiceNow. Only the executor writes outside, and only after a person approves.
- **Rule 4.** The watch reads numbers. No model takes part in the verdict.
- The cost ceiling and `guardrails.json`. No Azure resource is added.
- K4: the nine-state life cycle already had `deploying`, `verifying` and `released`.

## Alternatives considered

- **Azure Monitor or a hosted Prometheus.** A cost, for a fake service on one laptop.
- **A model reads the graphs.** Thresholds give the same answer every time and can be tested.
- **Automatic rollback.** Nothing here can deploy, and a wrong rollback is a second incident.
- **A separate change kind for degraded releases.** The close code already says it.

## Migration

`make migrate` (revision `0009`), then `make db-roles`, then add `THALAM_WATCHER_PASSWORD` to `.env`.

## Rollback

Stop running `make watch`, then `alembic downgrade 0008` (it loses stored watches and deployments).
