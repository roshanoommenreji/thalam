# Lab 21: DORA's four metrics per team, from history Thalam already keeps

> **Status 2026-12-25:** SPEC-022 R1 to R7 are proved by tests that need no database and no model. R8 (three
> golden questions for the real-model pick) is run by CI's `evals` job. The live check on the staging VM
> is recorded at the end once it has been run.

What this proves: deployment frequency, release lead time, change failure rate and time to restore are
computed per team from the release states and post-release watches already stored, read-only, and a thin
sample says so instead of showing a percentage. [SPEC-022](../specs/SPEC-022-phase-7-dora-metrics.md),
[ACR-021](../../blueprint/changes/ACR-021-phase-7-dora-metrics.md).

## How each figure is made

| Metric | Rule |
|---|---|
| Deployment frequency | `released` events in the last 28 days, per week |
| Release lead time | median of `released` minus `scoped` per release. It is the release's own clock, **not** commit to production: pull-request merge times are seeded (SPEC-010), so they cannot be used. A release with no `scoped` event is left out and counted |
| Change failure rate | releases later `rolled_back`, or whose first post-release watch was `degraded`, over releases released. Fewer than 3 releases shows "not enough data", never a percentage |
| Time to restore | median from the first failure signal to the next `healthy` watch or `released` event of the same component. A failure with no restore yet is "still open" and is not averaged in |

A team is the component owner in the catalog; a release with a blank owner is listed as `unowned`.

## Reproduce it

Without a database (the figures themselves, SPEC-022-R1 to R5):

```
uv run pytest services/shared/tests/test_dora.py -q
```

With the stack up (`make db-up`, `make migrate`, `make db-roles`, `make load`, then some deployments and
watches from Lab 10):

```
make dora
```

It reads as `thalam_reader` in one REPEATABLE READ transaction and writes nothing (SPEC-022-R6). In chat:
"Give me our DORA metrics for each team", or name a team to narrow it (SPEC-022-R7).

Sample output, from the test's own histories:

```
team-pay · last 28 days
  deployments: 3 releases, 0.75 a week
  release lead time: 20 h median (3 releases, 0 left out)
  change failure rate: 33% (1 of 3)
  time to restore: 10 h median (1 restored, 0 still open)
team-shop · last 28 days
  deployments: 1 release, 0.25 a week
  release lead time: 10 h median (1 release, 0 left out)
  change failure rate: not enough data (1 release, needs 3)
  time to restore: no failures to restore
release lead time runs from `scoped` to `released`; it is not commit to production
```

## What it does not do

- It does not grade a team. There are no bands, because a band invites an argument about the wrong thing.
- It does not write. The agent's role may only SELECT these tables, and a test reads the source for any write.
- It does not call a model for the figures. The chat model sees only the lines the code made, and the output
  guard still checks its summary.

## If something fails

| Symptom | Cause | Fix |
|---|---|---|
| `make dora` says Postgres is not reachable | the stack is down, or `make load` never ran | `make db-up`, `make migrate`, `make db-roles`, `make load` |
| every team shows "no data" | nothing was released in the last 28 days | run `make deploy` and `make watch`, or check the dates of the loaded events |
| a rate looks wrong | the sample is small, or a failure is counted by rule 2 | read the counts printed beside it |

## Live check on staging (2026-12-25)

Staging ran the signed image of the SPEC-023 merge (11 of 11 verify checks). `make dora` was run from the laptop against the live staging database through an SSH tunnel, as `thalam_reader`: it printed the four teams (checkout, finance, pricing, storefront), each as "no data: no release went out in the last 28 days", which is true of the fixture company, and it wrote nothing. The chat, signed in on the staging web page, answered "Give me our DORA metrics for each team." with the same four lines from the stored facts, and the model's one-line summary agreed. The page was served by the real agent role, so the lookup works under the agent's SELECT-only grants. What this does not show is a team with enough releases to print percentages: that is proved by the tests in `test_dora.py`, because the fixture has no recent releases.
