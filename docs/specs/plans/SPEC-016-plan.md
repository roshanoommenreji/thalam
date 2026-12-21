# SPEC-016 plan: the restore drill

Spec: [SPEC-016](../SPEC-016-phase-7-restore-drill.md). Tests first; each test says `# covers:`.

## What real teams do

1. Logical dump (`pg_dump`) taken before a planned teardown, restored into the new instance. Fits
   a database measured in megabytes, and it needs nothing the VM does not already have.
2. Volume snapshot or managed-database backup. Costs a resource and a guardrail change; out of scope.
3. Continuous archiving (WAL, point in time). Right for production data, wrong for a session VM.

Chosen: 1, taken over SSH like `make staging-records` (SPEC-013-R10), which stays as it is.

## Design

- New `scripts/ops/staging_backup.py`, one responsibility: dump, record, verify, restore, prune.
  `staging.down` calls `dump()` before any Terraform step. `make staging-restore` runs `restore()`.
- Folder: `STAGING_BACKUP_DIR`, default `<repo>/backups/` (in `.gitignore`). A folder inside the
  repo other than `backups/` is refused (R7).
- Dump: `pg_dump --data-only --disable-triggers --exclude-table=alembic_version`, run inside
  `deploy/postgres` as the container's admin role. Data only, because the fresh VM's migration job
  has already made the schema; `alembic_version` stays what the new VM says.
- Record `thalam-<UTC time>.json` beside `thalam-<UTC time>.sql`: time, cluster, rows per table, SHA-256
  of the file. Counts only; no row contents (R4).
- Accept a dump only if it has the completion marker and a `COPY` for every table that has rows (R2).
- Restore: verify the hash, count rows on the VM, refuse if any table has rows unless `--replace`
  (then truncate all but `alembic_version`), load in one transaction (`psql -1 -v ON_ERROR_STOP=1`),
  then count again and compare with the record (R5, R6, R10).
- `down`: no VM means nothing to dump; Azure unable to say means refuse; a failed dump means refuse
  unless `--no-dump` (R2, R3).
- Prune: keep the newest 5 (`thalam-*.sql` and its `.json`), nothing else (R8).

## Tasks

1. Tests for R1 to R8 in `scripts/ops/test_staging_backup.py` (red).
2. `staging_backup.py`, then the `down` change, `--no-dump`, the `restore` entry and Makefile target (green).
3. `.gitignore` and a test that keeps it there (R7); R9 is the existing keys test plus a test that the
   restore command uses the admin role from the container, not the agent's.
4. Lab 15, ADR for "dump to the laptop, no Azure storage", architecture, journal, cost, README, dashboard.
5. Live proof (R10): session A then B, each needs Roshan's go; Roshan runs `make staging-down`.
