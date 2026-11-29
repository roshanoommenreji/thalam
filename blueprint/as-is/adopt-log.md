# Adopt log: Thalam, Melam WP-20 step 1 (by hand)

Written 2026-11-29. Base: `origin/main` 2829a63, branch `adopt/melam-as-is`. Read-only discovery by a Sonnet lane.
Nothing was pushed, no PR opened. No Jira, Confluence, `.env` or Azure was touched.

## 1. Intake note (C12 step 1)

**Change wanted next.** Finish Phase 1, "the release graph, local" (SPEC-002, Jira THL-2): plan Tasks 8 to 12 (THL-35
to THL-39), ending with Roshan running Lab 01. Exit gate: "what must ship before `cart-api 2.3`?" answered from
Postgres with no model.

**What is live.** Nothing is deployed. Live means: CI and the `main` ruleset on a public repo (25 PRs so far); a
Postgres 16 container on the laptop; and, per Lab 00 and the 2026-11-22 journal, an Azure resource group with the
cost fence (budgets, policy, a brake runbook, a parked Claude deployment). The Azure part is UNCONFIRMED here: I
did not query Azure. Users: Roshan only.

**In flight at 2829a63 (when I started).**

| Plan task | Jira | State | Evidence |
|---|---|---|---|
| 0 Jira stories | THL-28..39 | done | plan checkboxes ticked |
| 1 packages, settings by name | THL-28 | merged | PR 16 |
| 2 Postgres in compose | THL-29 | merged | PR 17 |
| 3 schema, DB test guard | THL-30 | merged | PR 18 |
| 4 two database roles | THL-31 | merged | PR 19 |
| 5 graph queries | THL-32 | merged, **fix open** | PR 20; fix commit 9b86ab5 on a local-only branch in Roshan's folder |
| 6 catalog reader | THL-33 | merged | PR 21 |
| 7 manifests, Jira files, calendar | THL-34 | merged | PR 24 (title says R5; the plan says R5 and R6, and R6's readers live in `files.py`/`text.py`) |
| 8 loader | THL-35 | not started | no branch, no PR, no `load.py` |
| 9 fixture company | THL-36 | not started | no `evals/` folder |
| 10 `graph_read` | THL-37 | not started | |
| 11 `make ask` | THL-38 | not started | |
| 12 Lab 01 and docs | THL-39 | not started | no ADR-0015, no Lab 01 |

Open PRs: 22 (Dependabot, CodeQL action) and 23 (Dependabot, `uv.lock`), both with green checks. Remote branches: nine
merged feat and docs branches were not deleted, although the plan says to merge with `--delete-branch`; the two
Dependabot branches. Jira was not read; `docs/jira-stories.json` is a saved copy that is never committed, so I could
not check story states.

**What happened while I worked.** The THL-32 fix merged as PR 25 (070b1aa) at 10:05 IST on 2026-11-29, with a second
commit (cf75303) I had not seen. It was drift item 1 for the first 15 minutes. I moved it to "closed", removed WP-01,
and wrote K8's ordering from the amended SPEC text in the PR diff without re-reading the new `graph.py`. The base
commit of this branch stays 2829a63, as the brief says.

**Freeze windows.** None found in the repo. The fixture company's December freeze (SPEC-002-R13) is test data, not
a real constraint. Ask Roshan if a real one exists (the plan says Lab 01 is his, on his own time).

**Environment and rules the pilot already has** (kept, per Adopt): its own `CLAUDE.md` and ten-item Definition of Done;
spec-first AI-DLC; ADRs, labs, journal, dashboard; Jira story per task; Claude merges after green checks. These differ
from Melam's lean tier and "Roshan merges every PR"; see `architecture/devops.md` and the card.

## 2. Time log (C12 step 11)

Minutes are wall-clock, estimated from `date` stamps taken between tool calls (start 09:49:21; the last file was written
at 10:08:24; this log took until about 10:11). Steps interleaved, so each row is rounded to the half minute and is
approximate to within a minute. Thinking time is inside the rows. I did not run a stopwatch per step.

| Step | What | Min | Slow, manual or surprising |
|---|---|---|---|
| 0 | Read the method, C12, K1, K5, the loader code | 1.5 | `melam/blueprint/arch.py` accepts extra keys, so I had to read `check.py` to learn rule A3 and the `@` rule. K1's prose does not say they apply to every project. |
| 1 | Intake: pilot CLAUDE.md, ROADMAP, SPEC-002, plan task headers, `gh pr list`, branches, journals | 3 | The 4,369-line plan had to be grepped for task boundaries. I found PR 25 only when I re-ran `gh pr list` near the end, by luck. |
| 2 | Architecture draft: convert the TOML, write three prose files | 3 | Manual mapping of the pilot's node kinds (`source`, `service`, `surface`, `model`, `target`, `platform`) onto K1's six. K1 has no place for the pilot's product flows, glossary, node `phase`, `access` or inputs and outputs, so they were dropped. |
| 3 | Code map: import edges, hotspots, co-change | 1.5 | One 90-line script, no existing tool. Only five import edges cross folders. The 0.5 co-change rule (C12 step 2) is useless at 48 commits and would merge `docs/` with everything. |
| 4 | Contracts: 11 files with exact shapes | 3.5 | The slowest step. I read `models.py`, the SQL, `catalog.py`, `company.py`, `graph.py`, Terraform and `guardrails.json` and typed the shapes out. About 40 percent (schema, grants, make targets, setting names, catalog and file rules) is mechanically derivable; the rest needed a call on what counts as "live". I fixed two claims after checking the source (the Jira version join, what `foundry-up` checks). |
| 5 | Drift report | 1.5 | The pilot's own `spec_coverage.py` gave the spec-to-test table for free. The best finds (R20 is why Phase 0 is still open; docs that cite files that do not exist) came from reading. I nearly called Phase 0's ROADMAP stale, and was wrong. |
| 6 | Characterisation list | 1 | Needs a gap analysis per contract, not a list of existing tests. K4, K7 and K9 have no direct test, and K10's required-check names are untested. |
| 7 | Delta plan, validated with Melam's loader | 3 | Reading plan tasks 8 to 12 for file lists. The checker passed the first time. Adding WP-08 (characterisation first) costs a wave on the critical path. |
| 8 | G-truth card | 1 | One page is easy; choosing the three drift items is the work. |
| - | Rework for PR 25 (fix, re-validate, reword six files) | 2 | Avoidable: the snapshot went stale in 16 minutes. |
| 11 | This log | 2 | |
| | **Total** | **22** | About 22 minutes of wall-clock for one lane, 09:49 to about 10:11. |

## 3. What this says about `melam adopt`

Facts, from one project that is ten days old, 120 files, about 11,000 lines of Python:

1. **Mechanical (about a third of the work):** the import map, hotspots, spec-to-test table, the K1 validation, name lists
   (settings, make targets, required checks), and the skeleton of each contract (tables, grants, regexes). A script
   would do these in seconds and would not make my two mistakes.
2. **Judgement (the rest):** where one component ends and another starts (`services/shared/` is two); what is "live"
   when nothing is deployed; which drift matters; that a local branch held the real behaviour; that PR 25 landed
   mid-read; whether Python APIs are contracts. A tool would present candidates, and Roshan's 15 minutes at G-truth
   still decides them.
3. **The clustering rule in C12 does not fit.** "Folder with source files, merge at 0.5 co-change" gave the right cut for
   `services/collector` but would have merged `docs/`, `ROADMAP.md` and `.env.example` into one blob, and it cannot split
   `services/shared/` by role. File-level `owns` needed human reading.
4. **A snapshot goes stale in minutes.** A real `discover` should record the commit it read and refuse to write the card
   if `origin/main` moved.

**My read:** automate three small helpers (imports and co-change report; settings, targets and checks name-list diff;
a `work.draft.toml` and `architecture.toml` validator that already exists as `melam check`), not a full `melam adopt`,
until a second, larger project shows the mechanical share is higher. One data point is not enough to build C12.

## 4. Contract and method problems found (for the coordinator, not guessed around)

- **K1 `sub`:** the pilot's `sub` is a subtitle; K1's `sub` is `C<nn>`. I used K1's meaning and moved subtitles into `definition`.
- **K1 rule A3** (`check_architecture`) requires `sub` and `owns` on every `component` or `guard` node in the system view, not
  only "Melam's own". So an Adopt draft cannot show a planned component at all, or it must invent an `owns` for code that does
  not exist. I left every planned part out (see `drift-report.md` item 1). The platform view has no A3, so the two views differ.
- **K1 has no place** for the product flows, the glossary, per-node build state, or `access`. The pilot's dashboard needs them, which is why
  two architecture files will exist (drift item 7).
- **"Frozen from day one" freezes the contract text, not the code.** The guard hook protects `blueprint/contracts/`, so a lane could
  still change `migrations/` or `db-roles.sql` and break K1 or K2 without touching a frozen file. Only the characterisation tests
  (WP-08) and Roshan's review stand in the way. Say so in the method, or add the code paths a contract describes to a watch list.
- **C12's open question** (draft contracts in `blueprint/as-is/contracts/` or `blueprint/contracts/`): I used `as-is/contracts/`.
  `melam check` reads contract ids only from `blueprint/contracts/`, so my validation passed the ids by hand.
- **Merge rule clash:** the pilot's plan lets Claude merge on green; Melam says Roshan merges every PR. This needs Roshan's decision before G1.

## 5. Not done, on purpose

No `melam.toml` (the brief limits me to `blueprint/as-is/`; C12 step 1 says to write one with `mode = "adopt"`), no `BASELINE.lock`,
no `.melam/` events, no Jira map. Those are for after G-truth.
