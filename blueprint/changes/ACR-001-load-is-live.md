# ACR-001: `make load` and the loader become live contract text

| Field | Value |
|---|---|
| Kind | minor (additive) |
| Version | ARCH-1.0 → ARCH-1.1 |
| Affects | `blueprint/contracts/K9-make-targets.md` (the table, "Planned, not live"), `blueprint/contracts/K7-collector-api.md` (rule 3, the loader), `blueprint/BASELINE.lock` |
| Impact | WP-04 and WP-05 read the database through the same K1 and K2 and are not affected. WP-06 documents `make load` in Lab 01 and reads the new K9 row. No WP owns these paths, so no lane is blocked |
| Status | proposed. Approval = Roshan merges this PR; closing it rejects it |

## Why

WP-02 (THL-35, PR 32) ships the loader and `make load`. Two live contracts still say they do not
exist: K9 lists `load` under "Planned, not live (so not frozen)", and K7 rule 3 says
`thalam_collector.load` and `python -m thalam_collector` are "not built yet". K9's own text says a
planned target joins the contract the day it merges, and K7 says the loader "gets its own contract
text when it merges". Leaving it stale would let the frozen text contradict the code on `main`.

## Change

1. **K9:** `load` becomes a row of the table: `uv run python -m thalam_collector load evals/company`,
   needs `db-up`, `migrate`, `db-roles`; reads `.env` in Python; connects as `thalam_loader`. The
   "Planned, not live" section keeps only `ask`. The count of targets goes from 19 to 20.
2. **K7:** rule 3 becomes the contract text for the loader:
   `load(session, company, *, now) -> Report` (`Report` holds `added`, `retired`, `warnings`; counts and
   names only) and `python -m thalam_collector load <folder>` with its exit codes (0 loaded, 1 a
   problem or Postgres unreachable, 2 a missing setting) and its output rule (counts, names and
   warnings only; never a URL, password or free text).
3. Re-lock as ARCH-1.1 (15 files; two hashes change).

Tests: `scripts/dev/test_makefile_targets.py` (WP-02's PR) already tolerates `load` as "live,
awaiting K9"; after this ACR a follow-up moves `load` into `K9_TARGETS` (20 targets).

## Alternatives considered

- **Leave K7 and K9 stale until Phase 1 ends.** Rejected: a frozen contract that denies a live
  command is the kind of drift Adopt mode exists to remove.
- **Put the loader's contract text into K1 or K2.** Rejected: K1 and K2 describe the database; the
  loader is C01's Python API and CLI.

## Migration

None. The code is already on `main` once WP-02 merges; this only brings the text in line.

## Rollback

Close the PR (nothing else changed), or revert the merge commit: the lock goes back to ARCH-1.0 and
the two contracts to their previous text.
