# ACR-009: Slack approval, one notice table, and a chat that waits (SPEC-008)

| Field | Value |
|---|---|
| Kind | minor (additive), but it **widens K2**, so it is high risk and reviewed as such |
| Version | ARCH-2.5 → ARCH-2.6 |
| Affects | K1, K2, K3, K9, `docs/architecture/architecture.toml`, `blueprint/BASELINE.lock` |
| Impact | One append-only table, three new grants (the approver's `approval_notice`, `execution` and `audit_event`; the agent's read of `outcome`), seven new setting names, two new make targets, one new dependency (`slack-sdk`). No existing table, grant or command changes behaviour |
| Status | approved (Roshan approved SPEC-008 on 2026-12-17, as written, including this K2 widening); applied to the contracts and the lock on 2026-12-17, in SPEC-008's Task 11 |

## Why

SPEC-007 left a person deciding in a terminal, and a chat that forgot its proposal as soon as it was
filed. A release manager decides where they already work, in Slack, and wants the chat that filed the
proposal to say what happened. That needs a program that holds the Slack tokens and nothing else, a
record of what it has already said (so a restart does not repeat a card), and a way for the paused
chat to learn the outcome. CLAUDE.md rule 3 still holds: nothing here lets the agent write.

## Change

1. **K1:** migration `0006` makes `approval_notice` (append-only; unique on proposal and kind; checks
   on kind, on the Slack channel ID and on the message time). Fourteen tables.
2. **K2, the widening:**
   - `thalam_approver` gains `SELECT, INSERT` on `approval_notice`, `SELECT` on `execution`, and
     `INSERT` on `audit_event` (a refused click leaves a row, as a chat turn does; it cannot read the
     trail back).
   - `thalam_agent` gains `SELECT` on `outcome`, so the gateway's resumer can wake the paused chat. It
     still cannot see a `decision` or an `execution`.
   - `thalam_loader` is revoked from the new table's sequence, like the other append-only tables.
3. **K3:** `SLACK_CHANNEL_ID`, `SLACK_APPROVERS`, `APPROVAL_FOUR_EYES`, `THALAM_ENV`,
   `APPROVAL_REMINDER_MINUTES`, `APPROVAL_ESCALATE_MINUTES` and `EXECUTOR_WATCH_SECONDS`; the two
   Slack tokens now belong to the approver (a test fails if another service names one).
4. **K9:** `approver` and `executor-watch`, making 41. Both are in `.claude/settings.json`'s `ask` list.
5. **Architecture:** the approver, the resumer and the watch get their code paths and flows in
   `docs/architecture/architecture.toml` and the overview.

## What does not change

- **Rule 3.** The agent's role has no write on the graph, on `decision`, `execution`, `outcome` or
  `approval_notice`. The approver writes `decision` and `approval_notice` only. The executor is the only
  writer to Jira and ServiceNow. The agent and gateway code may not name a Slack token, a write setting
  or the executor (tests fail if they do).
- **Four-eyes is on by default.** It can be switched off only when `THALAM_ENV` is `local`, and a
  decision made that way says so in its stored reason.
- The cost ceiling and every number in `guardrails.json`. No Azure resource is added; Slack is on its
  free tier and the approver reaches it outbound only.
- K4 to K8, K10, K11.

## Alternatives considered

- **The executor posts the cards.** It would then hold a Slack token as well as the write keys; the
  approver holds Slack and no write key, so a leak of either exposes less.
- **The web gateway receives Slack's clicks over HTTP.** It needs a public address. Socket Mode is
  outbound only (Kaval ADR-0026).
- **Update a status column when a card is sent.** Breaks "append-only and nobody edits". The notice rows
  are the record, and "due" is derived from them and the proposal's age.
- **Let a new question cancel a paused chat.** LangGraph does that silently, and the outcome would then
  never reach the chat; a paused thread refuses questions instead.

## Migration

`make migrate` (revision `0006`), then `make db-roles` (the new grants).

## Rollback

`alembic downgrade 0005` drops `approval_notice`. Stop `make approver`: proposals stay open and
`make decide` still works.
