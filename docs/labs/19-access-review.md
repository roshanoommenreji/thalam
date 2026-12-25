# Lab 19: the access review, and keeping it true

> **Status 2026-12-25:** SPEC-020-R1 to R6 are proved by tests that read files (no database, no VM).
> R7 is proved for the three standing Azure assignments; the VM's two are checked on the next staging day.

What this proves: one reviewed file, `docs/security/access-review.md`, lists every database role, secret
and Azure role assignment, and a test fails the day it and the code disagree.
[SPEC-020](../specs/SPEC-020-phase-8-access-review.md), [ACR-020](../../blueprint/changes/ACR-020-phase-8-access-review.md).

## Run it

```
make access-review      # what ends within 14 days, and what has no end date; always exits 0
make test               # includes services/shared/tests/test_access_review.py
```

To add a role, secret or Azure assignment: add it to the code, then add its row to the review. The test
names the one that is missing. The "Ends" cell is a date, `unknown`, or `none, because ...`.

## What the tests compare

| Review table | Compared with |
|---|---|
| Database roles (and their writes) | `scripts/ops/db-roles.sql`, parsed GRANT by GRANT; a column-level UPDATE counts; a REVOKE ALL clears |
| Secrets and tokens | `infra/modules/staging-vm/secrets.json` plus every credential-shaped name in `.env.example` |
| Azure role assignments | every `azurerm_role_assignment` under `infra/`; none may be Owner, Contributor or User Access Administrator; no custom role may grant `*` |

The agent's writes are held to `proposal`, `audit_event`, `model_call` (all insert-only) and its chat
state. A guard fails the build if the file holds anything that looks like a key, UUID, address or long
random string.

## Live check on Azure (SPEC-020-R7)

Run 2026-12-25, read-only (`az role assignment list` on the resource group, no VM running). Azure
reported three assignments: the session brake role on the resource group, the deployment brake role on
the Claude account, and Key Vault Secrets Officer on the key vault for the person who applies the
guardrails. They match the review's `session`, `brake` and `vault_owner` rows; there were none extra and
none broad. `secrets` and `self_off` belong to the staging VM's identity and exist only while a VM does:
check them on the next staging day (`make staging-up`, the same command, `make staging-down`).

## What the first run showed

- 12 secrets have no known end date (Entra client secret, Jira read and write tokens, Slack tokens,
  ServiceNow passwords, and the Foundry, Langfuse and search keys). That is the finding: `make
  access-review` lists them, and Roshan can write the real dates in the file.
- The agent role also writes `model_call` (the cost log). The draft spec's R6 forgot it; the test made it
  explicit and the spec was amended.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| A test says a role's writes differ | the grants changed: update the "Writes" cell from what the test prints |
| "a UUID" or "an IPv4 address" in the review | a value slipped in; names only (CLAUDE.md 6) |
| `make access-review` lists a token as ending | it is within 14 days of its date: rotate it, then update the date |
