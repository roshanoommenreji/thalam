# ACR-004: the read-only chat agent (SPEC-003)

| Field | Value |
|---|---|
| Kind | minor (additive), with one security-relevant part (K2) |
| Version | ARCH-2.0 → ARCH-2.1 |
| Affects | K1, K2, K3, K9, K10, `blueprint/BASELINE.lock` |
| Impact | Adds the first model-driven component. No existing command, table or role changes behaviour |
| Status | approved (Roshan merged it with PR #50); applied to the contracts and the lock on 2026-12-12 |

## Why

SPEC-003 (approved 2026-12-11) adds a chat agent. It needs somewhere to keep conversations and an
audit trail, and a database login that can do that and nothing more.

## Change

1. **K1:** an eighth table, `audit_event` (append-only), and a schema `agent` for LangGraph's
   checkpoint tables.
2. **K2:** a new role `thalam_agent`: `SELECT` on the seven graph tables; `INSERT` on
   `audit_event`; `SELECT`, `INSERT`, `UPDATE` on `agent.checkpoints`, `agent.checkpoint_blobs`
   and `agent.checkpoint_writes`; no `CREATE`, no temp tables. `thalam_reader` and
   `thalam_loader` gain nothing except the reader's existing "every table in `public`".
3. **K3:** `THALAM_AGENT_PASSWORD`.
4. **K9:** `chat`, `evals`, `jira-csv`, `jira-check`; and `lint` also covers `evals/`, which now
   holds Python.
5. **K10:** a sixth required check, `evals`.

## Alternatives considered

Giving `thalam_reader` the writes: rejected, because `make ask` would gain write access.

## Migration

`make migrate`, then `make db-roles` with `THALAM_AGENT_PASSWORD` set in `.env`.

## Rollback

`alembic downgrade 0001`, `DROP ROLE thalam_agent`, remove `evals` from the ruleset.
