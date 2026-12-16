# ACR-008: the proposal chain, two database roles, a policy and an executor (SPEC-007)

| Field | Value |
|---|---|
| Kind | minor (additive), but it **widens K2**, so it is high risk and reviewed as such |
| Version | ARCH-2.4 → ARCH-2.5 |
| Affects | K1, K2, K3, K9, `docs/architecture/architecture.toml`, `blueprint/BASELINE.lock` |
| Impact | Four append-only tables, two new Postgres roles, one new grant for the agent role, nine new setting names, six new make targets, one pinned binary (OPA) in a git-ignored folder. No existing table, grant or command changes behaviour |
| Status | approved (Roshan approved SPEC-007 on 2026-12-14, "Yes, approve all of it", including the K2 widening); applied to the contracts and the lock on 2026-12-14, in SPEC-007's last task |

## Why

Phase 3 lets Thalam change something outside itself for the first time: a Jira version and a
ServiceNow change for a release. CLAUDE.md rule 3 says the agent never holds write credentials, so the
write needs its own component, its own database role and its own approval record. SPEC-007 builds
the chain `proposal → decision → execution → outcome` (Kaval's, unchanged), the policy that can
refuse a proposal, and an executor that is dry-run by default.

## Change

1. **K1:** migration `0005` makes `proposal`, `decision`, `execution` and `outcome`, all append-only,
   with the component and version validated by a CHECK as well as in code, and one `decision` and one
   `outcome` at most per proposal. Thirteen tables.
2. **K2, the widening.** Two new roles and one new grant:
   - `thalam_agent` gains `SELECT` and `INSERT` on `proposal` and nothing else among the four: it
     files a proposal and reads proposals back to find an open duplicate. It cannot see a decision.
   - `thalam_approver` (new): `SELECT` on `proposal` and `outcome`; `SELECT`, `INSERT` on `decision`.
   - `thalam_executor` (new): `SELECT` on `proposal`, `decision` and the seven graph tables;
     `SELECT`, `INSERT` on `execution` and `outcome`.
   - `thalam_loader` is revoked from the four new sequences, as it already is from the audit and
     model-call ones.
   - No role can `UPDATE`, `DELETE` or `TRUNCATE` any of the four. None is a superuser. The
     per-role grant tests list every grant, so a stray one fails a test.
3. **K3:** `THALAM_APPROVER_PASSWORD`, `THALAM_EXECUTOR_PASSWORD`, `JIRA_WRITE_EMAIL`,
   `JIRA_WRITE_PROJECT`, `JIRA_WRITE_TOKEN`, `SERVICENOW_WRITE_USER`, `SERVICENOW_WRITE_PASSWORD`,
   `EXECUTOR_MODE` and `PROPOSAL_EXPIRY_MINUTES`. The write names were already placeholders in
   `.env.example`; they are now read, by the executor only.
4. **K9:** six targets, `proposals`, `decide`, `executor`, `executor-live`, `opa-install` and
   `policy-test`, making 39. `executor-live` is in `.claude/settings.json`'s `ask` list.
5. **Architecture:** the proposal chain, the policy, the executor and its two targets get their code
   paths and what slice 1 does in `docs/architecture/architecture.toml`; the overview lists the four
   tables.

## What does not change

- **Rule 3 still holds.** The agent's role has no write on the graph, on `decision`, `execution` or
  `outcome`; the agent and gateway code may not name a write setting or import the executor (a test
  fails if they do). The one new thing the agent can do is insert a row that says what it would like.
- **Nothing the agent files can be approved by the agent.** It cannot read a decision, and the
  executor acts only on a decision written by a different role.
- The cost ceiling and every number in `guardrails.json`. No Azure resource is added; OPA runs
  locally as a subprocess.
- K4 to K8, K10, K11.

## Alternatives considered

- **One `thalam_writer` role for approver and executor.** Then the process that writes to Jira could
  also write its own approval. Two roles make "approved by someone else" a database fact.
- **The agent writes through the executor's role.** Rejected by rule 3.
- **A unique index on `proposal.idempotency_key`.** It would also block a legitimate second
  proposal once an earlier one has finished. The agent dedupes within the open window under an
  advisory lock instead (SPEC-007-R3).
- **Update a proposal's status in place.** Breaks "append-only and nobody edits"; "open" is derived
  from the rows that exist.
- **The OPA Python bindings or a policy re-written in Python.** One `policy.rego`, run by the real
  engine, is the only way both sides can be shown to use the same rules.

## Migration

`make migrate` (revision `0005`), then `make db-roles` (creates the two roles from
`THALAM_APPROVER_PASSWORD` and `THALAM_EXECUTOR_PASSWORD`, which the setup writes into the
git-ignored `.env`), then `make opa-install`.

## Rollback

`alembic downgrade 0004` drops the four tables; `make db-roles` no longer grants on them. Remove the
two roles by hand. With `JIRA_WRITE_*` and `SERVICENOW_WRITE_*` blank the executor says it is not
configured and does nothing, and it starts in dry-run in any case.
