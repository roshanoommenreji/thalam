# ACR-002: `make ask`, `load_graph` and `ask` become live contract text

| Field | Value |
|---|---|
| Kind | minor (additive) |
| Version | ARCH-1.1 → ARCH-1.2 |
| Affects | `blueprint/contracts/K9-make-targets.md` (the table, "Planned, not live"), `blueprint/contracts/K8-graph-api.md` (rule 6), `blueprint/BASELINE.lock` |
| Impact | WP-06 documents `make ask` in Lab 01 and reads the new K9 row; WP-07 records Lab 01's answers. No WP owns these paths, so no lane is blocked |
| Status | proposed. Approval = Roshan merges this PR; closing it rejects it |

## Why

WP-04 (THL-37, PR 35) shipped `graph_read.load_graph`, and WP-05 (THL-38, PR 36) shipped `ask` and
`make ask`. Two live contracts still say they do not exist: K9 lists `ask` under "Planned, not
live", and K8 rule 6 says `load_graph` and `ask` are "not built yet". K9's text says a planned
target joins the contract the day it merges. Same reason as ACR-001 for `load`.

## Change

1. **K9:** `ask` becomes a row of the table (`uv run python -m thalam_shared.ask $Q`, as
   `thalam_reader` at REPEATABLE READ; `Q` reaches the recipe as an environment variable and is only
   split into words). The "Planned, not live" section is removed: nothing is planned any more. The
   count of targets goes from 20 to 21.
2. **K8:** rule 6 becomes the contract text for the two readers of the graph:
   `graph_read.load_graph(session) -> Graph` (reads the six tables a Graph needs in the caller's
   transaction, never free text; the caller picks role and isolation), and
   `python -m thalam_shared.ask before <component> <version> | upstream <component> |
   downstream <component> | order`, with its exit codes (0 answered, 3 answered with blockers or a
   loop, 2 an unknown name, bad input or a missing setting, 1 Postgres unreachable or an unreadable
   graph) and its output rule (names, versions, ranges, states and dates only).
3. Test (not frozen, same PR): `scripts/dev/test_makefile_targets.py` moves `ask` from `PLANNED`
   into `K9_TARGETS` (21 targets) and drops the "awaiting K9" test.
4. Re-lock as ARCH-1.2 (15 files; two hashes change).

## Alternatives considered

- **Leave K8 and K9 stale until Phase 1 closes.** Rejected for the same reason as ACR-001: a frozen
  contract that denies a live command is drift.
- **Fold this into WP-06's documentation PR.** Rejected: frozen files change only through an ACR of
  their own, and WP-06 does not own `blueprint/`.

## Migration

None. The code is on `main` already; this only brings the text in line.

## Rollback

Close the PR, or revert its merge commit: the lock goes back to ARCH-1.1 and the two contracts and
the test to their previous text.
