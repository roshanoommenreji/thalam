# ACR-010: the readiness gate, three tables, a sixth role and two targets (SPEC-009)

| Field | Value |
|---|---|
| Kind | minor (additive), but it **widens K2**, so it is high risk and reviewed as such |
| Version | ARCH-2.6 → ARCH-2.7 |
| Affects | K1, K2, K3, K9, `docs/architecture/architecture.toml`, `blueprint/BASELINE.lock` |
| Impact | Three append-only tables, one new database role, one new column and two widened checks on `proposal` and `execution`, two new setting names, two new make targets. No existing table, grant or command changes behaviour |
| Status | approved (Roshan approved SPEC-009 on 2026-12-17, as written, including this K2 widening); applied to the contracts and the lock on 2026-12-17, in SPEC-009's Task 10 |

## Why

Phase 3 lets a person approve a release's records. Nothing yet says whether a release is *ready*: CI,
scope, scans, upstream dependencies, change approval and freeze windows are checked by memory and
spreadsheet. A go that nobody can trace to evidence is a guess. The gate runs twelve checks, stores the
run, and lets a go proposal rest on a run the policy can inspect. CLAUDE.md rule 3 still holds: nothing
here lets the agent write.

## Change

1. **K1:** migration `0007` makes `check_run`, `check_result` and `release_evidence` (all append-only;
   the run table is `check_run` because `check` is a reserved word in SQL). It adds `proposal.check_run_id`
   (nullable, required for the two new kinds and forbidden for the old one), widens `proposal.kind` to
   `release_records`, `release_go` and `release_no_go`, and adds the step word `go.record` to `execution`.
   Seventeen tables.
2. **K2, the widening:**
   - A sixth role, `thalam_checker`: `SELECT` on the graph, the calendar and `release_evidence`;
     `SELECT` and `INSERT` on `check_run` and `check_result`; nothing else. It cannot read a proposal, a
     decision, an execution, an outcome or the audit trail.
   - `thalam_agent` gains `SELECT` on `check_run` and `check_result`; `thalam_approver` the same (a
     go card counts blocking failures); `thalam_executor` gains `SELECT` on `check_run` (it asks the policy
     again with the run's verdict and age); `thalam_loader` gains `SELECT` and `INSERT` on
     `release_evidence` and no sequence grants on the three new tables.
   - No role may `UPDATE`, `DELETE` or `TRUNCATE` any of the three.
3. **K3:** `READINESS_MAX_AGE_MINUTES` and `THALAM_CHECKER_PASSWORD`.
4. **K9:** `seed-evidence` and `check`, making 43. Neither is on the `ask` list: `check` reads the
   sandboxes read-only and writes only its own two tables, and `seed-evidence` writes only the seeded table.
5. **Architecture:** a `checker` component, its edges and a corrected readiness flow in
   `docs/architecture/architecture.toml`; the table count and the role count in the blueprint documents.

## What does not change

- **Rule 3.** The agent's role has `SELECT` on two new tables and no write on them. The chat cannot run
  the gate; a test fails if agent or gateway code names the checker's role or an insert into its tables.
  The checker holds no Jira or ServiceNow write setting (a test scans its source). The executor's new
  step writes nothing outside Postgres.
- **Rule 4.** Only keys, counts and fixed words reach a report or a card. A reason is one of a fixed list
  the database also checks; an evidence pointer is a key or an id matching a pattern the database checks.
- Four-eyes, the 240-minute expiry and `EXECUTOR_MODE` defaulting to dry-run.
- The cost ceiling and every number in `guardrails.json`. No Azure resource is added.
- K4 to K8, K10, K11.

## Alternatives considered

- **Let the chat run the gate.** The run writes rows, and the agent's only write is a proposal.
- **Store the run in a `check_run` column on `release_event`.** Release events are written once per state
  change by the loader; a run is a different thing, written by a different role, many times a day.
- **Call the evidence "live" by reading a real CI.** There is no real pipeline in this project yet. The
  evidence is seeded behind an interface and every report says so; a real adapter replaces it later
  without touching a check.

## Migration

`make migrate` (revision `0007`), then `make db-roles` (the new role and grants), then
`make seed-evidence`.

## Rollback

`alembic downgrade 0006` drops the three tables, the column and restores both checks (it fails while a
go or no-go proposal exists, which is the honest outcome: the history would be lost). Stop running
`make check`: proposals of the old kind are unaffected.
