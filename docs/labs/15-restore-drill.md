# Lab 15: save the database before the VM goes, and put it back

> **Status 2026-12-22: every proof is done.** SPEC-016-R1 to R9 are proved by
> `scripts/ops/test_staging_backup.py`, and SPEC-016-R10 by three sessions on Azure:
> - **Session A** made data and `make staging-down` saved it (204 rows) before deleting.
> - **Session B** (a fresh VM) refused a plain restore because the VM had seeded rows (as designed),
>   then **failed on `--replace`**: the dump also held the chat-state tables (`agent` schema), and a
>   fresh VM already has a row in `agent.checkpoint_migrations`, so the load hit a duplicate key and
>   rolled back, leaving nothing half-loaded. **Fixed:** tables are named `schema.table`, `public`
>   and `agent` are both saved, and each VM's own version tables (`alembic_version`,
>   `checkpoint_migrations`) are left out.
> - **After the fix, on the same VM:** make data, save (204 rows in 27 tables), restore with
>   `--replace`: counts match the record and the hashes of every `check_run` and `check_result` row
>   are identical before and after.
> - **Session C (a different fresh VM), SPEC-016-R10:** `make staging-restore FLAGS="--replace --name
>   thalam-<time>.sql"` with the dump `staging-down` saved at the end of session B: 204 rows in 27
>   tables matched the record, and the row hashes equal those session B held. The dump from session A
>   predates the fix and cannot be restored by the fixed code.

What you will see: `make staging-down` saves the database to your laptop first and refuses to delete
if it cannot; the next session's VM gets the data back, and the row counts match. Cost: ₹0 of new
resources; two short staging sessions at about ₹14 an hour. Design:
[SPEC-016](../specs/SPEC-016-phase-7-restore-drill.md), [ADR-0029](../adr/0029-phase-7-database-dump-to-the-laptop.md).

## Before you start

- Labs 11 to 14 done: guardrails applied, `make vault-push`, an SSH key, `az login`.
- Know that the dump holds proposals, audit rows and chat text. It stays in `backups/` (ignored by
  git). `.env` may set `STAGING_BACKUP_DIR` to another folder **outside** the repository.

## Session A: make some data, then delete the VM

1. `make staging-up`, open the tunnel it prints, send a chat message that files a proposal (Lab 12).
2. Note one proposal: its id and title.
3. `make staging-down`. It prints `ok  database saved: thalam-<time>.sql (N rows in M tables)`,
   then deletes. Open `backups/thalam-<time>.json`: the time, the cluster, a count per table and a
   hash. There are no rows in it.
4. `make azure-sweep`: clean.

## Session B: restore into a fresh VM and compare

1. `make staging-up`, wait until the pods are up (the migration job has made the tables).
2. `make staging-restore`. It checks the hash, counts the VM's rows (all zero), loads the dump in
   one transaction, counts again and prints `ok  restored ...: N rows in M tables match`.
3. Open the tunnel; the proposal from step A.2 is there with the same title.
4. `make staging-down` (it saves again), then `make azure-sweep`.

## The refusals, on purpose

| You do | You see |
|---|---|
| `make staging-restore` on a database that has rows | `REFUSED  the database already has rows`; add `FLAGS=--replace` to empty it first |
| Edit a `.sql` file, then restore it | `REFUSED  ... does not match its record` before any row is touched |
| `make staging-down` when the dump fails (database not up, SSH down) | `REFUSED  nothing was deleted and the VM is still billing`; fix it or `make staging-down FLAGS=--no-dump` |
| `make staging-down` when Azure cannot say if a VM exists | `REFUSED  could not tell ...` |
| `STAGING_BACKUP_DIR` inside the repository but not `backups/` | `FAIL  ... only backups/ is ignored by git` |

## What it does not do

- It does not survive a lost laptop, and does not run when the VM is deleted by the 6-hour limit or
  the 02:00 brake (ADR-0029).
- It does not save models, code, secrets or `alembic_version`: the new VM downloads the models, Flux
  installs the code, Key Vault holds the secrets, and the new VM's migration sets the schema.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `could not count the rows: is the database up?` | The pod is not ready yet (or SSH failed). `make staging-verify` shows pod state; wait, then repeat. |
| `tables are missing (did the migration run?)` on restore | The VM is too new. Wait for the migration job to finish, then repeat. |
| `the restore did not finish, or the row counts do not match` (found live: a duplicate key on `checkpoint_migrations`, fixed) | psql stopped on an error and rolled everything back (one transaction). Nothing was half-loaded; read the VM's postgres log and repeat. |
