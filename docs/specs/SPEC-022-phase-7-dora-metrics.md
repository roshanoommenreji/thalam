# SPEC-022 — DORA's four key metrics, per team

- **Status:** Built
- **Roadmap phase / Jira:** Phase 7 (last open item) · THL-8
- **Approved by / date:** Roshan, 2026-12-25, with the defaults for questions 1 to 5

> One page. If it will take longer to review than the code it produces, it is too big: split it or cut it.
> `CLAUDE.md` wins over anything written here.

## Intent

Roshan wants to see, for each team, how releases are really going: how often they ship, how long a change
takes to reach production, how often a release fails, and how fast it is put right. Thalam already stores
every release's state history and every post-release watch ([ADR-0024](../adr/0024-phase-6-post-release-watch.md)
left DORA as "a later spec" because it needs that history). This spec computes the four metrics from those
rows, read-only, and answers them in chat.

## Out of scope

- Judging a team ("elite", "low"). The numbers are shown; bands invite arguments about the wrong thing.
- Commit-level lead time. The merged pull requests are seeded, with no merge times (SPEC-010); a real Git
  host adapter would add them later.
- Any write. This reads `release_event`, `deployment` and `watch_run` as `thalam_reader` and writes nothing.
- A dashboard page. The metrics are a command and a chat answer.

## Numbers

No new spend, no new table, no model call for the figures themselves. A window of the last 28 days by
default; a team's figure needs at least 3 releases in the window, or it says "not enough data" with the count.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Lead time: with no merge times, use the release's own clock: from its `scoped` event (work fixed) to `released`, labelled "release lead time" and not the textbook "commit to production"? | Approved (default) | 2026-12-25 |
| 2 | Change failure rate: a release counts as failed if it was later `rolled_back`, or its first post-release watch was `degraded`? | Approved (default) | 2026-12-25 |
| 3 | Time to restore: from the first `degraded` watch (or the `rolled_back` event, whichever is first) to the next `healthy` watch or `released` of the same component; "still open" if none yet? | Approved (default) | 2026-12-25 |
| 4 | Answer it in chat as a new lookup on the closed menu (with 3 new golden questions, the pass mark unchanged), and as `make dora`? | Approved (default) | 2026-12-25 |
| 5 | A team is the component owner's team in the catalog; a release with no owner is listed under "unowned" and not dropped? | Approved (default) | 2026-12-25 |

## Requirements

Each one is testable. IDs are never reused.

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-022-R1 | `thalam_shared.dora` is a pure function from release, event, deployment and watch rows to four numbers per team over a window. **Deployment frequency** is `released` events per week | `services/shared/tests/test_dora.py::test_deployment_frequency_counts_released_events_per_week` |
| SPEC-022-R2 | **Lead time** is the median of `released` minus `scoped` per release, in hours; a release with no `scoped` event is left out and counted as "left out" | `services/shared/tests/test_dora.py::test_lead_time_is_the_median_and_names_what_it_left_out` |
| SPEC-022-R3 | **Change failure rate** is failed releases over released releases, by the rule in question 2; a rate with fewer than 3 releases says "not enough data" and shows the count, never a percentage | `services/shared/tests/test_dora.py::test_failure_rate_and_the_small_sample_rule` |
| SPEC-022-R4 | **Time to restore** is the median from the first failure signal to the restoring event; a failure with no restore yet is "still open" and is not averaged in | `services/shared/tests/test_dora.py::test_restore_time_and_open_failures` |
| SPEC-022-R5 | Every figure says its window, its count and what it left out. A team with no releases shows zeros and "no data", never an error; a release with no owner appears as "unowned" | `services/shared/tests/test_dora.py::test_every_figure_carries_its_window_count_and_gaps` |
| SPEC-022-R6 | `make dora` prints the table, reading as `thalam_reader` in one transaction; K9 lists the target | `scripts/dev/test_makefile_targets.py` and `services/shared/tests/test_dora.py::test_make_dora_reads_only` |
| SPEC-022-R7 | The chat has a `dora` lookup on the closed menu: it answers from the same function, takes an optional team, never a free-form query, and the menu still has no write path | `services/agent/tests/test_lookup_dora.py::test_the_lookup_answers_from_the_function_and_is_read_only` |
| SPEC-022-R8 | The real-model pick eval has 3 new golden questions for it and still passes at its mark; a DORA question is not sent to another lookup | `evals/chat/test_chat_evals.py` (CI) |

## Failure and safety

The risk is a number that looks precise and means little: a median of two releases, or a failure rate that
quietly drops releases. R3 and R5 are there so that a thin sample says so, and every figure shows what was left
out. The metrics are read-only (CLAUDE.md rule 3); the only text that reaches the model is the figures the code
computed, so nothing planted can change them (rule 4). If the lookup is wrong, `make dora` is the check.

## Done when

The four metrics are computed, tested, and answered in chat; ROADMAP's DORA box is ticked, Phase 7's header is
`[x]` and THL-8 is Done; Lab 21 shows them on the fixture company and, on a staging day, on the live copy.

## Measured (filled in at the end)

Built 2026-12-25. CI's evals passed on all four shards at the unchanged pick mark, with the three golden DORA
questions. The first CI run caught a real gap: the input screen's topic rail refused "Give me our DORA metrics"
as off-topic, so five on-topic DORA examples were added. Live check on a staging day is shared with SPEC-023's.
Defects after merge: none known. Model tokens: none for the figures.
