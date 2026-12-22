# SPEC-016 — Phase 7, slice 3c: the restore drill

- **Status:** Built
- **Roadmap phase / Jira:** Phase 7 · THL-8
- **Approved by / date:** Roshan, 2026-12-21 (with the defaults in questions 5 and 6)

> One page. `CLAUDE.md` wins over anything written here.

## Intent

The VM, its disk and the database inside it are deleted after every session, so everything Thalam
learned or decided on a VM (proposals, approvals, audit rows, release graph) is lost each time.
Before that is acceptable, a person must be able to save the database before a delete and put it
back into a new VM, and know the copy is whole. This closes Phase 7 (ROADMAP: "restore drills").

## Out of scope

- Anything but Postgres. Code and config come from git through Flux, secrets from Key Vault, and
  the model files are downloaded again (about 4 minutes; saved by nothing here).
- Backups that survive the laptop (Azure Blob needs a storage account, a guardrail change and an
  ADR; see FS-6's cost reasoning). A lost laptop loses the dump. Said plainly in the lab.
- Saving data when the VM goes away on its own (6-hour self-shutdown, 02:00 brake). Those only
  deallocate or delete; nothing runs a dump first. A timer on the VM was considered and left out.
- Point-in-time recovery, replication, a managed database (on the "never without a conversation" list).

## Numbers

Volume: the fixture company's database, megabytes. Cost: **₹0 of new resources**; the proof costs one
short staging session (about ₹14 an hour, under an hour). Sensitivity: the dump holds proposals,
audit rows and chat text, so it is **gitignored** and stays on the laptop; secrets are not in the
database (Key Vault holds them).

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | What is protected? | Postgres only | 2026-12-21 |
| 2 | Where does the backup go? | A dump to Roshan's laptop | 2026-12-21 |
| 3 | When does the dump run? | In `staging-down`, before the delete | 2026-12-21 |
| 4 | What proves it? | Restore into a fresh VM and compare | 2026-12-21 |
| 5 | If the dump fails, does `staging-down` still delete? **Default: it refuses, and `--no-dump` deletes anyway.** A VM that cannot be deleted bills ₹14 an hour, so the override must be one flag, and the 6-hour and 02:00 limits still apply. | Default accepted: refuse, `--no-dump` overrides | 2026-12-21 |
| 6 | Keep how many dumps? | Default accepted: the last 5, in a gitignored folder | 2026-12-21 |

## Requirements

| ID | Requirement | Proved by |
|---|---|---|
| SPEC-016-R1 | `staging-down` dumps the database from the VM to a gitignored folder on the laptop before it deletes anything | `scripts/ops/test_staging_session.py` (fakes) |
| SPEC-016-R2 | A dump that fails, is empty or is too small to hold the tables is a refusal: nothing is deleted and the output says what to do (`--no-dump` to delete anyway) | same |
| SPEC-016-R3 | `--no-dump` deletes without a dump, says so, and is the only way to skip it | same |
| SPEC-016-R4 | Each dump has a record next to it: time, row count per table and a hash of the file, with no row contents | same |
| SPEC-016-R5 | `make staging-restore` loads the newest (or a named) dump into a running session's database, and refuses a dump whose hash does not match its record | same |
| SPEC-016-R6 | A restore into a database that already has rows is refused unless told to replace them | same |
| SPEC-016-R7 | The dump folder is in `.gitignore`, and nothing from it can be committed (gitleaks and a test) | test; gitleaks |
| SPEC-016-R8 | Only the last N dumps are kept; older ones are deleted by the command, never anything else | same |
| SPEC-016-R9 | The restore runs as the database's own admin role on the VM, never from the agent role, and the agent's read-only role is unchanged (K9 still passes) | existing keys test; test |
| SPEC-016-R10 | Live: session A has data, `staging-down` dumps it; session B is restored; the per-table row counts and the hash of one proposal's row match the record | live: `docs/labs/15-restore-drill.md` |

## Failure and safety

- **Dump fails:** nothing is deleted, the VM keeps billing until the person acts, and the output
  says so with the exact next command. The 6-hour self-shutdown and 02:00 brake still bound the cost.
- **Wrong or corrupt dump:** the hash check refuses it before any row is touched.
- **Restore over live data:** refused unless asked to replace (R6).
- **CLAUDE.md:** touches constraint 3 only by keeping the agent role read-only (R9), and constraint 6
  (the dump never enters git, R7). No Azure resource is added, so no guardrail changes.
- **Turned off:** `--no-dump` on teardown; not running `staging-restore`.

## Done when

R1 to R10 proved; Lab 15 lets a stranger repeat it; ADR for "dump to the laptop, no Azure storage";
the sweep is clean after the proof session. Phase 7 is then closed in the ROADMAP (slice 2's live
proof, Lab 12, is tracked separately).

## Measured (filled in at the end)

**2026-12-22:** R1 to R9 built and tested with a fake VM (16 tests). The live proof found one defect
the tests could not: the first dump included the `agent` schema, and a fresh VM's own
`checkpoint_migrations` row made the load fail (rolled back whole). Fixed (tables named
`schema.table`, `public` and `agent` saved, each VM's version tables left out). On a VM after the
fix: 204 rows in 27 tables, counts and row hashes identical. Then the strict R10, in a third session: the dump saved from the second VM was restored into a
different, fresh VM, `--replace`: 204 rows in 27 tables matched the record, and the row hashes of
`check_run` and `check_result` equal those the first VM held. 

Hours · pages reviewed · defects after merge · tokens used · did the spec catch anything the old way
would have missed?
