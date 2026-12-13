# ACR-006: the input screen's verdicts and the web chat's names (SPEC-005)

| Field | Value |
|---|---|
| Kind | minor (additive) |
| Version | ARCH-2.2 → ARCH-2.3 |
| Affects | K1, K3, K9, `blueprint/BASELINE.lock` |
| Impact | One column on an existing table, new setting names, four new make targets. No table, role, grant or existing command changes behaviour |
| Status | approved (Roshan approved SPEC-005 on 2026-12-13); applied to the contracts and the lock on 2026-12-13, in SPEC-005's last task |

## Why

SPEC-005 puts the chat behind an Entra login and screens every question before any model sees it.
R9 requires each screen layer's verdict in the audit row, with no question text, and the gateway and
the screen read settings by name.

## Change

1. **K1:** `audit_event` gains `screen` (text, NOT NULL, default empty): the layer names, verdicts and
   scores of the input screen, and for a redaction a count and never a value (`pii:ok email=1;
   injection:ok 0.00; topic:ok 0.76`). Migration `0004`. Rows written before it hold the empty string.
   `audit_event` stays append-only for the agent; the table count stays nine.
2. **K3:** the new names, added with the code that reads them: `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`,
   `ENTRA_CLIENT_SECRET`, `WEB_ORIGIN`, `WEB_ALLOWED_USERS`, `WEB_SESSION_MINUTES`,
   `WEB_MAX_QUESTION`, `WEB_QUESTIONS_PER_MINUTE` (the gateway) and `SCREEN_MODEL_DIR` (the screen).
3. **K9:** four targets, `screen-models`, `web-build`, `web-test` and `web`, making 29.

## What does not change

K2. The agent role gains no grant: the screen runs in its process and the gateway holds no database
role of its own beyond the agent's. No component gains a write path (CLAUDE.md rule 3).

## Alternatives considered

- A separate `screen_verdict` table: a second write per turn and a join to read one decision.
  Rejected; one row per turn already exists and the verdicts are about that turn.
- A `jsonb` column: nothing queries inside it yet, and the line is the form the trace carries too.
  Revisit if a dashboard needs the scores as numbers.

## Migration

`make migrate` (migration 0004). No `make db-roles` is needed: a column carries its table's grants.

## Rollback

`alembic downgrade 0003`. The column and its contents are dropped; no other table is touched.
