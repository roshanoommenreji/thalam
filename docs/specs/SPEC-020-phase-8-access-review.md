# SPEC-020 — Final access review: every role, token and identity, what it can do, when it ends

- **Status:** Built
- **Roadmap phase / Jira:** Phase 8 · THL-8 (slice D)
- **Approved by / date:** Roshan, 2026-12-25, with the defaults for questions 1 to 4

> One page. If it will take longer to review than the code it produces, it is too big: split it or cut it.
> `CLAUDE.md` wins over anything written here.

## Intent

Roshan needs one reviewed list of everything that can act on Thalam's behalf (database roles, Azure
identities and role assignments, Key Vault secrets, Slack, Jira and ServiceNow tokens), with what each
may do, who holds it and when it ends. Today the facts are spread over `db-roles.sql`, Terraform,
`secrets.json` and memory. The list must be a file a test keeps honest, so it cannot go stale the way a
spreadsheet does. This is the Phase 8 roadmap item "Final access review".

## Out of scope

- The threat model and the red-team pass against OWASP's LLM and agentic lists (SPEC-021).
- Rotating any token. A token near its end is reported, not replaced.
- Changing any grant. A grant found too wide is written up and fixed in its own change with an ADR.
- Prod. This reviews the code, Terraform and the staging VM; prod runs the same files.

## Numbers

No new spend: the review reads files, and R5 is a read-only look at Azure on a VM that is already up for
another check. Data sensitivity: the file names secrets and never holds a value, an address, an account
or tenant id, or a resource name (CLAUDE.md constraint 6; the repo is public).

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Where does the review live: `docs/security/access-review.md` (one file, a table per kind)? | default: yes | Approved (default) | 2026-12-25 |
| 2 | How soon before an end date should a token be reported: 14 days? | default: 14 | Approved (default) | 2026-12-25 |
| 3 | The Jira write token expires on a date I only know from you: do you want to give each token's end date now, or should the review say "unknown" and fail until you do? | default: say unknown, report it, do not fail the build | Approved (default) | 2026-12-25 |
| 4 | R5 asks Azure (read-only) for the role assignments on the resource group. Allowed on the staging VM day, no other cost? | default: yes | Approved (default) | 2026-12-25 |

## Requirements

Each one is testable. IDs are never reused.

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-020-R1 | Every database role created in `scripts/ops/db-roles.sql` has a row in the review, with what it may read and write, taken from the grants and not retyped | `services/shared/tests/test_access_review.py::test_every_database_role_is_in_the_review` |
| SPEC-020-R2 | Every secret name in `infra/modules/staging-vm/secrets.json` and every setting in `.env.example` that holds a token or password has a row: who holds it, what it can do, and an end date or "none, because ..." | `services/shared/tests/test_access_review.py::test_every_secret_is_in_the_review` |
| SPEC-020-R3 | Every `azurerm_role_assignment` in `infra/` has a row, and none is Owner or Contributor on a subscription | `services/shared/tests/test_access_review.py::test_every_azure_role_is_in_the_review_and_none_is_broad` |
| SPEC-020-R4 | A row in the review that is not in the code is an error (the review cannot keep a removed role alive) | `services/shared/tests/test_access_review.py::test_no_row_without_a_source` |
| SPEC-020-R5 | `make access-review` prints what ends within the report window, what has no end date and why, and exits 0; given a date in the past, it names the token | `scripts/ops/test_access_review_report.py::test_a_token_near_its_end_is_named` |
| SPEC-020-R6 | The review says the agent has no write access: the agent role may INSERT only into `proposal`, `audit_event` and `model_call` (the cost log, added on build: it was missing from the first draft) and write its own chat state in the `agent` schema; nothing else | `services/shared/tests/test_access_review.py::test_the_agent_role_writes_only_where_the_rules_say` |
| SPEC-020-R7 | On Azure: the role assignments Azure reports for the resource group match the review's rows, none missing, none extra. The three standing ones are checked with no VM (read-only); the VM's two (`secrets`, `self_off`) exist only while a VM does, so they are checked on a staging day (amended on build) | live: `docs/labs/19-access-review.md` |

## Failure and safety

A stale review is the failure: R4 and R1 to R3 make CI fail the day code and file disagree. The review
holds names, never values; the test refuses a line that looks like a key, a UUID or an address. It reads
files only, so it cannot change access. Touches CLAUDE.md constraints 3 (read-only agent, R6) and 6
(secrets never in git).

## Done when

The review is committed and CI keeps it honest; `make access-review` runs; R7 is recorded in Lab 19;
ADR only if a grant is found too wide; journal, README, vault and dashboard updated.

## Measured (filled in at the end)

Hours · pages reviewed · defects after merge · tokens used · did the spec catch anything the old way
would have missed?
