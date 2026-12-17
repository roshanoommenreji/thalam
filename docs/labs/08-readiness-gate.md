# Lab 08 — The readiness gate

Proves SPEC-009-R15 and the live parts of R8, R9 and R12 ([spec](../specs/SPEC-009-phase-4-readiness-gate.md);
shape in [ADR-0022](../adr/0022-phase-4-readiness-gate.md)). **Read this first: the CI, scan, image, SBOM
and rollback-plan evidence is seeded, not from a real pipeline.** A green run shows the gate works, not
that a release is safe. Jira scope, the ServiceNow change, the dependency graph and the freeze windows
are real (read-only).

**Never write here** (CLAUDE.md rule 6): tokens, instance URLs, Slack or channel IDs.

**You need:** Lab 07's setup (Postgres, the company loaded, Jira and ServiceNow read settings, Slack
approver settings) and `THALAM_CHECKER_PASSWORD` in `.env`. **Cost:** ₹0.

## 1. Set up
`make db-up`, `make migrate` (revision 0007), `make db-roles` (six roles), `make seed-evidence`.

## 2. A real run
`make check COMPONENT=payments-gw VERSION=3.2.1` printed `no-go (run 198)`: `scope_done` FAIL for the open
Jira issue FIN-411; every other check passed (change CHG0030008 approved and in its window), and the last
line said `evidence: seeded, not from a real pipeline`. Exit code 1.

## 3. A go the policy refuses
Filed a go citing run 198 through the chat's lookup code: proposal 2243, refused (`check_blocking`),
"it cannot be approved", and the chat is not paused. The executor recorded it `refused`.

## 4. A no-go, approved in Slack
Filed a no-go: proposal 2244. `make approver` posted a card naming the run, its age and its blocking
failures, with "approving only records it". Roshan clicked **Approve**; `make executor-watch` recorded
`go.record done`, outcome `done`, **no Jira or ServiceNow call**; the card was edited to "approved and
recorded: nothing was released or changed".

## 5. Not run live
- A real **go** (no fixture release is clean against the real sandboxes; nothing in them was edited).
- A **stale** run refused (tests: `test_go_no_go.py`, `test_go_record.py`; Rego: `go_sweep`).
- The web chat asking for readiness (the lookups are covered by tests and the 3 golden questions).

## What went wrong, and what it taught
- `check` is a reserved SQL word; the table is `check_run`.
- The first live filing used a hand-built pick (the chat's model was not involved); the lookups, policy,
  card and executor were the real ones.
- A watch that is live acts on every approved proposal: check `make proposals` before starting it.
- The chat evals now take about 44 min on the laptop; the CI limit moved from 30 to 50 min.
