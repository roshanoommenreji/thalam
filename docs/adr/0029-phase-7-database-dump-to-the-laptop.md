# ADR-0029 — Save the session database to the laptop, not to Azure

- **Status:** Accepted (with SPEC-016, approved by Roshan 2026-12-21)
- **Date:** 2026-12-21
- **Deciders:** Roshan
- **Story:** THL-8 · [SPEC-016](../specs/SPEC-016-phase-7-restore-drill.md) · [ADR-0025](0025-phase-7-one-vm-and-its-brake.md)

## Context

The VM, its disk and the Postgres inside it are deleted after every session. Before that is
acceptable, a person must be able to save the database and put it into a new VM, and know the copy
is whole. The data is megabytes. It holds proposals, audit rows and chat text.

## What real teams do

1. **Logical dump before a planned teardown** (`pg_dump`), restored into the new instance. Standard
   for a small database that is rebuilt on purpose.
2. **Volume snapshot or managed-database backup.** Needs a managed resource or a snapshot plan; a
   managed database is on the "never without a conversation" list (CLAUDE.md).
3. **Continuous archiving (WAL) with point-in-time recovery.** Right for production data that must
   survive a crash; far more than a session VM needs.

## Decision

1. **A logical dump** (option 1), taken over SSH inside the database container as its own admin
   role, so the agent's read-only role is not used (CLAUDE.md rule 3).
2. **It goes to the laptop**, in `backups/` (git-ignored) or `STAGING_BACKUP_DIR` outside the
   repository. No Azure storage account: that is a new resource, a guardrail change and a new place
   for chat text to live.
3. **It runs inside `make staging-down`, before any delete.** A dump that fails, is cut off or is
   missing a table with rows stops the delete. `--no-dump` is the one way past, because a VM that
   cannot be deleted bills about ₹14 an hour (the 6-hour limit and the 02:00 brake still bound it).
4. **A record beside each dump** holds the time, the cluster, a row count per table and a SHA-256.
   No row contents. A restore refuses a file that does not match its record.
5. **A restore needs an empty database**, or `--replace`, and ends by counting rows again and
   comparing them with the record.
6. **The last 5 dumps are kept.** Only files this command made are ever pruned.

## What this does not protect against

- **A lost or wiped laptop** loses the dumps. Said in Lab 15. An off-laptop copy is a later,
  separate decision with its own cost and guardrail review.
- **A VM that goes away on its own** (6-hour self-shutdown, 02:00 brake, a deleted resource group):
  nothing runs a dump first, so that session's data is lost.
- **Changes after the dump.** A dump is a point in time, not a log.
- **A dump on the laptop is readable by anyone who can read the laptop.** It is git-ignored and
  never printed; encrypting it is not done.

## Alternatives rejected

- **Azure Blob storage:** new resource and guardrail change for megabytes of data.
- **A timer on the VM that dumps before the self-shutdown:** it would need somewhere to put the file
  that outlives the VM, which is the Blob question again.
- **Skipping the check (always delete):** a forgotten save would be silent. A refusal with a
  one-flag override is loud and still cheap to bypass.
