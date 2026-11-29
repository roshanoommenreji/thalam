# Drift report: where Thalam's documents and its code disagree

> Melam WP-20, step 5. `origin/main` 2829a63, read-only. Ranked by what hurts G-truth most, then
> by cost to fix. "Evidence" is a path or a command that shows it. Nothing here was changed. The
> pilot's own spec-to-test table (`scripts/dev/spec_coverage.py`, run from the worktree) already
> tracks one kind of drift well; the other kinds had no tool and were found by reading.

## Ranked

| # | Drift | Kind | Severity | Evidence |
|---|---|---|---|---|
| 1 | **Most of the documented system has no code.** The pilot's `architecture.toml` has 27 system nodes, 15 Azure, 6 infra and 18 devops nodes. In the code only the collector (reader half) and the release graph exist, plus the Azure guardrails and CI. Absent: `agent`, `guard`, `router`, `gateway`, `proposals`, `policy/` (OPA), `executor`, Slack approval, Langfuse, Ollama, Foundry IQ, and the Jira, Git, CI, Prometheus, ServiceNow and Kaval collectors. `pyproject.toml` has none of FastAPI, LangGraph, LangChain or OPA. This is the plan, not a bug, but the architecture files read as if it exists. The dashboard tints each node by its phase marker, so the picture is only as good as ROADMAP. | documented, absent | high | `docs/architecture/architecture.toml`; `git ls-files services` (two packages); `pyproject.toml` dependencies |
| 2 | **Every story edits the same shared files, so lanes would collide.** `.env.example` (10 of 48 commits), `Makefile` (7), `ROADMAP.md` (8), `CLAUDE.md` (6), `README.md` (4), `ci.yml` (6) change in most stories, and nobody owns them. In the delta plan WP-02 and WP-05 both edit `Makefile`, and WP-06 and WP-07 both edit the SPEC-002 file, `ROADMAP.md` and the lab. Melam's K1 rule 6 forbids two WPs in one wave owning the same file, so the plan has to serialise them. | owner-less hotspot | high for Melam | `git log --since=180.days --name-only`; `../work.draft.toml` |
| 3 | **The architecture overview names tables the schema does not have, and misses ones it does.** `overview.md` lists `proposal`, `decision`, `execution`, `outcome`, `check`, `check_result`, `audit_event` and the LangGraph checkpoint tables (none exist) and gives `dependency` a version constraint (the column is not there: the range lives on `release_need`). It does not list `release_need` or `release_event`, which exist. SPEC-002's "Done when" already schedules this fix for Task 12. | documented vs code | medium | `docs/architecture/overview.md` "Core entities"; `services/shared/thalam_shared/models.py` |
| 4 | **Documents point at files that do not exist yet.** ROADMAP and SPEC-002 cite `docs/adr/0015-phase-1-shape.md`, `docs/labs/01-release-graph.md`, `evals/company/`, `thalam_collector/load.py`, `thalam_shared/graph_read.py` and `ask.py`; the README's repository map lists `agent`, `guard`, `gateway`, `executor` under `services/` and a `policy/` and an `evals/` folder, and none exists. `spec_coverage.py` lists the missing proof files by design for a Draft or Approved spec. | documented, absent | medium | `python scripts/dev/spec_coverage.py` ("Not written yet" column); `README.md` "Repository map" |
| 5 | **Specs with no test, today.** SPEC-002: R7, R8, R12, R13 have no citing test at all; R6 is half covered (readers, not the loader); R1, R3 and R15 await a lab. SPEC-001: R1, R2, R9 and R20 are proved only by lab evidence, and R20's evidence says `_not run yet_`, which is why SPEC-001 is still Approved and Phase 0 still `[~]`. That is deliberate and correct, not stale. | specs with no tests | medium | `python scripts/dev/spec_coverage.py` |
| 6 | **Terraform is never validated in CI.** `infra/` has Python tests for the policy JSON and the runbook, but no `terraform validate` or `plan` in `ci.yml`. The only check is Roshan's local `make guardrails-plan`, on code that can delete a resource. | unguarded interface | medium | `.github/workflows/ci.yml` (no terraform step); K11 |
| 7 | **Two architecture files will exist.** The pilot's `docs/architecture/architecture.toml` drives its dashboard; Melam wants `blueprint/architecture/architecture.toml`. Two sources for one picture will drift the day they differ. | process | medium | `scripts/tracking/dashboard.py` reads the docs copy |
| 8 | **Stale permission list.** `.claude/settings.json` allows or asks for `make up`, `down`, `nuke`, `lab-up`, `kubectl`, `helm` and `opa`, none of which the Makefile or repo has. Inherited from Kaval. Harmless, but a permission for something that does not exist hides what is really allowed. | stale config | low | `.claude/settings.json`, `Makefile` |
| 9 | **`pgvector` is installed, and nothing uses a vector.** The image is `pgvector/pgvector`, the docs say "Postgres + pgvector", and no table has a vector column or `CREATE EXTENSION`. Intended for Phase 2's knowledge, so low. | documented, not used | low | `compose.yaml`; `models.py` |
| 10 | **Hooks are local.** CLAUDE.md says gitleaks and the commit rules run at commit time; they do so only where `make hooks` was run, and CI repeats both. A fresh clone, or this worktree, commits without them unless they are installed. | process | low | `scripts/dev/install-hooks.sh`; `.git/hooks` |
| - | **Closed while this discovery ran: the THL-32 fix.** On 2026-11-28 Roshan chose "a lower in-flight version ships first" (commit 9b86ab5, then cf75303), held on a local branch only. It merged as PR 25 (070b1aa, 2026-11-29 04:35 UTC), after this draft's base (2829a63). It touches `graph.py`, `test_graph.py`, the SPEC-002 R10 and R11 text and the 2026-11-28 journal. K8's ordering rules follow the amended SPEC text, not a re-read of the new code, so re-read it before the lock. The plan's WP-01 is removed. Kept here because it was the biggest item an hour earlier, and because a frozen baseline made from `main` a few minutes sooner would have frozen the rejected ordering. | decision not on main | closed | `gh pr view 25` |

## What the code does that no document says

- `services/conftest.py` imports `scripts/ops/db_roles.py`, so a service test depends on a script folder.
- `scripts/tracking/dashboard.py` imports `scripts/dev/spec_coverage.py` and `scripts/ops/azure_cli.py`
  through a `pythonpath` list in `pyproject.toml`: three script folders are one package in practice.
- `thalam_collector` and `thalam_shared` are installed as one wheel with two packages; a `services/<x>`
  folder is not a deployable unit yet.

## Cheapest fixes first (for after G-truth, not now)

1. Decide whether planned components stay in `architecture.toml` marked planned, or move to the ROADMAP only (items 1, 4, 7).
2. Decide the shared-file policy: one owner for `Makefile` and `.env.example`, or serialise (item 2).
3. Add `terraform validate` to CI, or say plainly in K11 that it is a manual check (item 6).
4. Re-read `graph.py` after PR 25 before K8 is frozen.
