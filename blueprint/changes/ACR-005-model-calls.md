# ACR-005: a record of every model call (SPEC-004)

| Field | Value |
|---|---|
| Kind | minor (additive), with one security-relevant part (K2) |
| Version | ARCH-2.1 → ARCH-2.2 |
| Affects | K1, K2, K3, K9, `blueprint/BASELINE.lock` |
| Impact | Adds one table and widens `thalam_agent` by two grants on it. No existing table, role or command changes behaviour |
| Status | approved (Roshan approved SPEC-004 on 2026-12-12); applied to the contracts and the lock on 2026-12-13, in SPEC-004's last task |

## Why

SPEC-004 (approved 2026-12-12) sends the pick step to a hosted model and caps its monthly spend
in code. A cap needs the month's spend, and a trace needs token counts, so each model call must
leave a row.

## Change

1. **K1:** a ninth table, `model_call` (append-only): `id`, `at`, `thread`, `purpose`, `provider`,
   `model`, `tokens_in`, `tokens_out`, `cost_usd`, `latency_ms`, `outcome`, `detail`. It holds
   numbers and names from our own vocabulary, no free text. CHECK constraints fix `purpose`,
   `provider` and `outcome`, so a typo cannot hide spend from the cap.
2. **K2:** `thalam_agent` gains `INSERT` and `SELECT` on `model_call` and nothing else there. This
   is the one place the agent may read back what it wrote: unlike `audit_event` (questions, which
   it may not read), these rows hold no text from a person. `thalam_loader` gains nothing and has
   no use of the new sequence. `thalam_reader` already reads every table in `public`. No role may
   `UPDATE`, `DELETE` or `TRUNCATE` it.
3. **K3:** the new settings (`LLM_HOSTED_ROUTES`, `LLM_MONTHLY_TOKEN_BUDGET_USD`, `LANGFUSE_*` and the
   Foundry names that code now reads), added with the code that reads them.

## Alternatives considered

- A counter file for the month's spend: lost on a second machine, not audited, and a file the
  agent could rewrite. Rejected.
- `SELECT` on `audit_event` for the agent so it could sum cost there: that table holds questions,
  and the agent's inability to read them back is a protection (SPEC-003-R10). Rejected.

## Migration

`make migrate` (migration 0003), then `make db-roles`.

## Rollback

`alembic downgrade 0002`, then `make db-roles` again (the grant disappears with the table).
