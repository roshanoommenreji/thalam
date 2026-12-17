# ADR-0022: Phase 4, a readiness gate that stores its runs and cannot be argued into a go

- **Status:** Accepted
- **Date:** 2026-12-17 (decisions dated 2026-12-17, in [SPEC-009](../specs/SPEC-009-phase-4-readiness-gate.md))
- **Deciders:** Roshan (approved SPEC-009 as written, including the defaults in questions 5 to 11 and the
  contracts change ACR-010)
- **Story:** THL-5 · built on one branch and merged once, at the end · the contracts that now describe
  it are K1, K2, K3 and K9 ([ACR-010](../../blueprint/changes/ACR-010-readiness-gate.md), ARCH-2.7)

## Context

1. **A go is only as good as what it rests on.** Today a release manager answers "is it ready?" from CI,
   Jira, ServiceNow and the freeze calendar by hand. The agent can now file proposals; it must not become
   a faster way to say yes without looking.
2. **There is no real pipeline here.** CI status, scans, signed images, SBOMs and rollback plans have no
   source in this project. Pretending otherwise would make a green fixture look like a green pipeline.
3. **[CLAUDE.md rules 3 and 4](../../CLAUDE.md) still hold.** The agent never writes; text from Jira,
   commits and scanners is data, not instructions.
4. **The cost ceiling still applies** ([ADR-0013](0013-cost-ceiling-1500-inr.md)). No model is called by
   the gate itself.

## Decision

1. **Twelve checks, each a pure function.** Each takes facts and returns `pass`, `fail` or `unknown`, a
   reason from a fixed list and an evidence pointer. They are code, not prompts, so the same facts always
   give the same answer and each has a passing and a failing test.
2. **Two severities, and unknown is a failure.** Eight checks block (CI, scope, scan, upstream, change
   approval, window, freeze, order) and four advise (signed image, SBOM, rollback plan, window overlap).
   A source that is down, or evidence that is missing, is `unknown`, which counts as a failure of that
   check's severity, never a pass. The verdict is `no-go` if any blocking check is not `pass`.
   *Rejected:* a single severity (a missing SBOM would stop every release, so people would learn to
   ignore the gate) and a score (a weighted sum can hide one disastrous failure behind eleven passes).
3. **Evidence behind an interface, seeded for now.** CI, scan, image, SBOM and rollback-plan evidence is
   read through one `Evidence` protocol; the one implementation reads a seeded table. Every report says
   "evidence: seeded, not from a real pipeline". Jira scope, the ServiceNow change, the dependency graph
   and the freeze windows are real. *Rejected:* calling a real CI now (none exists to call) and keeping
   the evidence in the test code (it could not be shown in a live run).
4. **A run is stored, and goes stale.** A run is one `check_run` row and twelve `check_result` rows,
   append-only. A run older than `READINESS_MAX_AGE_MINUTES` (default 60) cannot back a go, judged by
   the database's clock (`proposal.at - check_run.at`), so the agent, the approver and the executor never
   disagree. *Rejected:* checking again at proposal time (the chat would then run the gate, which writes).
5. **The policy refuses a go, outside the model.** A go that cites a run with a blocking failure, an
   unknown, or a stale run is `never` (reasons `check_blocking`, `check_stale`) and a refused proposal
   can never be approved. A no-go is always `ask`, even in a freeze or for a final-state release, because
   saying no is always safe. The call (go or no-go) is the person's own word in the question; the run and
   its age come from the database. The executor asks the policy again before it records anything.
6. **The chat reads and never runs.** `thalam_agent` may `SELECT` the two tables and cannot write them; a
   separate program, `thalam_checker`, runs the gate as its own role. A fooled model cannot start a run,
   edit a result or make a stale one look fresh.
7. **An approved go records a decision and does nothing else.** The executor's step `go.record` writes one
   `execution` row and one `outcome` row in Postgres and calls no outside system. Whether to release is
   still a person's decision in a later phase. The outcome words for a go say "nothing was released or
   changed".
8. **The idempotency key is per run.** `release_go:<component>@<version>:run<id>`. A go refused on a
   failing run must not block the go a fixed release earns on its next run.
9. **Words come from code.** One shared table maps each reason to a sentence; the report, the chat answer
   and the Slack card all use it. An evidence pointer must match a pattern or it is not shown.

## Consequences

- **Good.** A go is traceable to a stored run; a wrong go is blocked by something other than the model; a
  real adapter later replaces the seed without touching a check, the policy or the card.
- **Costly.** Evidence is fixture data until a real pipeline exists: a green run proves the gate works,
  not that a release is safe. The lab and every report say so.
- **Cost:** ₹0 (Postgres and the existing read-only sandboxes; nothing new in Azure).
- **Rollback.** `alembic downgrade 0006`, which refuses while go or no-go proposals exist.

## What to revisit

- When a real CI, scanner and registry exist: write the adapters and flip `source` to `live`.
- When releases are many: a schedule or webhook that runs the gate by itself (out of scope here).
- Whether `window_overlap` should block once teams share capacity (question 4 deferred it).
