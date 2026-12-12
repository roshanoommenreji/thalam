# Thalam: DevOps, as it is (draft for G-truth)

> Source: `.github/workflows/`, `CLAUDE.md`, `docs/specs/plans/SPEC-002-plan.md`, `gh pr list`, git
> history. The pilot already runs a spec-first method (AI-DLC, ADR-0010) very close to Melam's.

## How a change reaches `main` today

1. A story branch `type/THL-<n>-slug`, one per story (a Jira story per plan task).
2. Local hooks (pre-commit secrets scan, commit-msg rules) where `make hooks` was run.
3. A pull request. Six required checks: `lint`, `test` (with a Postgres service), `secrets`,
   `codeql (python)`, `codeql (actions)`, `evals` (the real local model, about 13 minutes). Zero approvals required. Squash merge only, linear history.
4. **The merge.** Per the SPEC-002 plan, Claude merges with `gh pr merge --squash` once the six
   checks are green, on Roshan's approval of the plan; "Roshan's approval of this plan is the go for each
   task's push, PR and merge". This is the sharpest difference from Melam, where Roshan merges every PR.
5. After the merge: move the Jira story, rebuild the dashboard and republish it, append the journal.
   That is steps 4 to 6 of the plan's story close-out, and the Definition of Done has ten items.

Nothing is built, signed, published or deployed after a merge. The planned release workflows
(`release.yml`, `promote.yml`, `rollback.yml`) and the `cd-release` and `cd-rollback` flows in the pilot's
own `architecture.toml` do not exist as files: they are Phase 7.

## What the pilot measures about itself (from git, 2026-11-18 to 2026-11-28)

| Fact | Value |
|---|---|
| Commits on `main` | 48: 22 squash-merged PRs, and 26 pushed straight to `main` before the first PR (2026-11-18, while the repo was being set up) (24 PRs at 2829a63; PRs 22 to 26 merged on 2026-11-29) |
| PRs per story | about 1, with some fix PRs (THL-24 took four, THL-32 got a fix in PR 25) |
| Commits touching docs | 32 of 48 (67%); docs only: 8 (17%) |
| Mean files per commit | 5.8 |
| Commit types | feat 16, fix 14, docs 14, chore 3, infra 1 |

## Where Melam would change it (for Roshan to accept or refuse at G-truth)

| Pilot today | Melam | Cost of switching |
|---|---|---|
| Claude merges after green checks | Roshan merges every PR | one rule in the plan and the ruleset (add one required review) |
| Ten-item DoD with lab, ADR, journal, cost, dashboard, Jira per story | four-item lean DoD | the pilot's own choice: it is a learning project that must produce docs, so Melam's `course` tier fits better than `lean` |
| Dashboard and Jira refreshed per story by hand | mirrors regenerated once per wave | needs the mirrors (WP-12) and a decision on which mirror the dashboard becomes |
| No frozen architecture | `BASELINE.lock` and the guard hook | start with the K1 to K11 files in `contracts/` |
| `main` ruleset with 0 approvals | the `arch-verify` check required | add the check once the lock exists |
