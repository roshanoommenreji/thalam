# ACR-003: the contracts follow Roshan's loader (ported from #37)

| Field | Value |
|---|---|
| Kind | major (breaks something) |
| Version | ARCH-1.2 → ARCH-2.0 |
| Affects | `blueprint/contracts/K5-catalog-files.md` (input rule), `blueprint/contracts/K6-company-files.md` (needs), `blueprint/contracts/K7-collector-api.md` (rule 3), `blueprint/contracts/K8-graph-api.md` (rule 2), `blueprint/BASELINE.lock` |
| Impact | WP-06 documents the loader and Lab 01 from this text; WP-07 records Lab 01's output. A catalog folder that loaded before (one with a subfolder, or an empty file) is now refused, which is why this is major |
| Status | proposed. Approval = Roshan merges this PR; closing it rejects it |

## Why

PR #39 ported Roshan's own THL-35 loader (#37) onto `main` in place of the one from #32, at his
call. His code is stricter and better tested, and it is the behaviour on `main`; the frozen text
still describes #32's. Roshan chose (2026-12-03) to keep the two commands' exit codes as they are:
`make load` uses 3 for a database error, `make ask` uses 3 for "answered with blockers".

## Change

1. **K5 (catalog input), major:** a subfolder of `catalog/` is a problem, not skipped, and so is a
   catalog file with no document in it (empty, or comments only). Reason, from #37: a component
   that silently drops out of the catalog is retired by the next load.
2. **K6 (needs):** a need's range is stored in `packaging`'s canonical spelling, so `">= 2.0.0"`
   and `">=2.0.0"` are one stored need. A multi-part range may be reordered
   (`>=2.0.0,<3` is stored as `<3,>=2.0.0`).
3. **K7 rule 3 (the loader):** exit codes 0 loaded, 1 problems in the files, 2 usage, a missing
   folder or a missing setting, 3 Postgres unreachable or refused, or any other database error.
   A database error prints `load failed: <driver class>, SQLSTATE <s>` (with a hint for 42501 and
   42P01). At most 50 problems print, then `and N more`. `Report` holds `added`, `updated`,
   `removed` (rows per table), `retired` and `revived` (component names). A naive `now` raises
   `ValueError`. History: a component that leaves the catalog is retired and keeps its releases,
   needs and events; the history check covers components still in the catalog; a back-dated event
   and a case-only rename are refused.
4. **K8 rule 2:** ranges are compared and shown in the canonical spelling of change 2.
5. Re-lock as ARCH-2.0 (15 files; four hashes change).

## Alternatives considered

- **Make the code match the old text.** Rejected: the old text described a loader that refused a
  component leaving the catalog with releases, which R4 and R6 together forbid (Roshan's
  2026-11-30 decision), and that missed back-dated events and the daylight-saving hour.
- **Align `ask`'s and `load`'s exit codes.** Offered and declined by Roshan (option A): two
  commands, each with its own codes, both recorded.

## Migration

A company folder with a subfolder in `catalog/`, or an empty catalog file, must be fixed before the
next load; the problem names the file. The fixture company has neither.

## Rollback

Close the PR, or revert its merge commit: the lock returns to ARCH-1.2. Reverting the code would
need its own PR (revert #39).
