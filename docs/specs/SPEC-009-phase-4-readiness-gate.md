# SPEC-009 — Phase 4: the pre-release readiness gate

- **Status:** Built
- **Roadmap phase / Jira:** Phase 4 · THL-5
- **Approved by / date:** Roshan, 2026-12-17, as written, including the defaults in questions 5 to 11

> `CLAUDE.md` wins over anything written here. Drafted through `superpowers:brainstorming` on
> 2026-12-17 ([ADR-0010](../adr/0010-ai-dlc-spec-driven-workflow.md)). Questions 1 to 4 were asked and
> answered by Roshan; the rest are the AI's defaults, which Roshan said to take ("go with recommended").

## Intent

A Release Manager today asks "is this release ready?" by chasing people: is CI green, is every ticket
done, did the scan find anything, has the change been approved, is it a freeze week, has the thing it
depends on shipped? This slice turns those questions into **checks as code**. One run writes a **readiness
report** for one release (a row per check, each with a plain reason and a pointer to its evidence), and a
person, or the chat on their behalf, can turn a clean report into a **go / no-go proposal** that goes
through the same ask, approve, execute path as Phase 3. A policy rule makes it impossible to file a "go"
while a blocking check fails. The agent still only reads and files; it never runs a check that writes.

```text
make check payments-gw 3.2.1            (role thalam_checker: reads Jira, ServiceNow, the graph, evidence;
  → 12 checks, each pass | fail | unknown, each blocking or advisory   writes only check + check_result)
  → check (one run: release, when, verdict go|no-go)  +  check_result (one row per check, with reason + evidence)

chat: "is payments-gw 3.2.1 ready?"     → reads the latest stored run, says what failed and what is stale
chat: "propose go for payments-gw 3.2.1" → files a go_no_go proposal citing one run (≤60 min old)
  → policy: go is `never` if that run has a blocking failure; no-go is always allowed
  → Slack card, a person decides, the executor records the outcome (it writes nothing outside Postgres)
```

## Out of scope

- **Real CI, scanner and registry adapters.** CI status, the security scan, the signed image, the SBOM and
  the rollback plan come from a seeded evidence table behind an interface (question 1). The adapters for
  GitHub Actions, a scanner and a registry are a later slice; the checks do not change when they arrive.
- **Running the gate in the background or on events** (a schedule, webhooks). On demand only (question 3).
- **What an approved "go" does** to a release (promotion, closing the change, release notes): Phases 5, 6
  and 7. In this slice an approved go is recorded and nothing else happens.
- **Capacity rules** (a cap per window, one team at a time) in conflict detection (question 4).
- **A web page for the report.** The chat and `make check` are the surfaces.
- **Hosting** the checker (Phase 7). It runs on the laptop, by hand.

## Numbers

- **Cost: ₹0.** No Azure resource, no model call in the gate itself (a run is plain code; the chat's
  answer about it uses the existing router and its caps). `guardrails.json` and the budgets are untouched.
- **Volume:** a handful of releases in flight, one run each a few times a day; 12 checks a run.
- **Data sensitivity:** component names, versions, Jira keys, counts and fixed reason words. Jira
  summaries, commit text and scan titles are untrusted: they never enter a reason, only a key or a count
  does (R10).
- **Latency:** a run finishes within **20 s** with the sandboxes up (the Jira and ServiceNow reads are the
  slow part); each external read has a 10 s timeout and a failed read is `unknown`, never `pass`.
- **Freshness:** a run older than **60 minutes** (setting `READINESS_MAX_AGE_MINUTES`, range 5 to 1440)
  cannot back a go proposal.
- **Risks to settle in the first tasks:**
  1. **Roles.** A new Postgres role `thalam_checker` (read the graph and evidence, insert `check` and
     `check_result`) and Jira and ServiceNow credentials for it. Fallback: reuse the agent's read-only
     credentials, which already exist; the checker gets no write key either way.
  2. **The fixture evidence must look like the real thing** so the swap is cheap. The interface is written
     first and the fixture is one implementation of it.
  3. **The evals job is at 22 to 28 minutes of 30.** Add no model eval in this slice beyond three golden
     questions; if the job would pass 30 minutes, raise the limit with a written reason first.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Where does evidence for CI, scan, image and rollback plan come from? | A seeded evidence table behind an adapter interface. Jira scope, ServiceNow change state, dependencies and freeze windows use the real sandboxes and graph. Not real GitHub Actions, not all fixtures | 2026-12-17 |
| 2 | What happens when a check fails? | Two severities. A blocking failure makes the verdict no-go and the policy makes a "go" proposal `never`. An advisory failure shows in the report and a person may still approve a go. The agent cannot override it | 2026-12-17 |
| 3 | When does the gate run? | On demand (`make check`, or the chat asking), stored, and a run older than 60 minutes cannot back a proposal. No background loop, no webhooks | 2026-12-17 |
| 4 | What is a cross-release conflict? | A release needs component Y and Y has a release in flight whose window overlaps (advisory) or that is planned to ship after it (blocking). No capacity caps | 2026-12-17 |

Questions 5 and later are the AI's defaults, approved when this spec is:

| # | Question | Proposal |
|---|---|---|
| 5 | Which checks are blocking? | Blocking: `ci_green`, `scope_done`, `scan_no_critical`, `upstream_ready`, `change_approved`, `in_window`, `not_frozen`, `order_ok`. Advisory: `image_signed`, `sbom_present`, `rollback_plan`, `window_overlap` |
| 6 | Can the chat run a check? | No. A run writes rows, and the agent's only write is a proposal. The chat reads the latest stored run and, if there is none or it is stale, says so and names `make check`. The agent role gains `SELECT` on `check` and `check_result` and nothing more |
| 7 | What is `unknown`? | A check that could not be answered (a read failed, no evidence exists). It is treated as a failure of that check's severity, never as a pass, and the reason says why |
| 8 | What does the executor do with an approved go? | Nothing outside Postgres: it records outcome `done` with the single step `go recorded`. A new action `go_no_go` is added to the policy as `ask`; the executor has no write code for it. Promotion is Phase 7 |
| 9 | Who can file a go or no-go? | Anyone who can file a proposal today (the web chat, the terminal). No-go proposals are always allowed; they carry the run too |
| 10 | Table names | `check` (one run), `check_result` (one row per check), `release_evidence` (the seeded evidence), all append-only: the fifteenth to seventeenth tables. Roadmap names `check`, `check_result`; `release_evidence` is added |
| 11 | Does a failing run block the next proposal for the same release? | No. A new run is a new row; the latest run is the one that counts |

## Requirements

Each one is testable. IDs are never reused.

> **Amended at build (2026-12-17).** The run table is `check_run` (`check` is a reserved word in SQL); a go or
> no-go proposal is kind `release_go` or `release_no_go` with a `check_run_id`; freshness is judged by the
> database as `proposal.at - check_run.at`; a no-go is allowed even in a freeze; the checker reuses the
> agent's read-only Jira and ServiceNow clients; the approver also reads `check_result`; the idempotency
> key of a go is per run. Test file names below are the ones that were built. ADR-0022 records why.

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-009-R1 | Migration `0007` adds `check_run` (`check` is a reserved SQL word), `check_result` and `release_evidence`, append-only (no `UPDATE` or `DELETE` for any role), with a unique `(check_run_id, name)` on results and a database check on verdict and result words. It also adds `proposal.check_run_id` (required for the two go kinds), widens `proposal.kind` to `release_go` and `release_no_go`, and adds the step word `go.record` to `execution` | `services/shared/tests/test_checks_schema.py` |
| SPEC-009-R2 | Grants are exact as K2: `thalam_checker` may `SELECT` the graph, calendar and evidence and `INSERT` `check_run` and `check_result` only; the agent and the approver gain `SELECT` on both, the executor on `check_run`, and none can write them; no role may update or delete any of the three | `services/shared/tests/test_exact_grants.py` |
| SPEC-009-R3 | **Checks as code.** Twelve named checks, each a pure function of its inputs returning `pass`, `fail` or `unknown`, a fixed reason and an evidence pointer (a Jira key, a change number, an evidence id): `ci_green`, `scope_done`, `scan_no_critical`, `image_signed`, `sbom_present`, `upstream_ready`, `change_approved`, `in_window`, `not_frozen`, `rollback_plan`, `order_ok`, `window_overlap`. Each has a passing and a failing case | `services/checker/tests/test_checks.py` |
| SPEC-009-R4 | **Severity and verdict.** Each check is blocking or advisory per question 5, held in one place. The run's verdict is `no-go` if any blocking check is `fail` or `unknown`, else `go`. Advisory results never change the verdict but are in the report | `services/checker/tests/test_verdict.py` |
| SPEC-009-R5 | **Real sources.** Scope reads the Jira fixVersion's issues, change approval reads the ServiceNow change, upstream and ordering use the Phase 1 graph and dependency queries, and freeze and window use `calendar_window` and the release's planned window. A read that fails or times out is `unknown`, never `pass` | `services/checker/tests/test_scope_and_change.py`, `services/checker/tests/test_conflicts.py` |
| SPEC-009-R6 | **Evidence behind an interface.** CI, scan, image, SBOM and rollback plan are read through one `Evidence` protocol; the seeded `release_evidence` table is the one implementation. A swap needs no change to a check. The fixture company ships with known good and known bad releases | `services/checker/tests/test_evidence.py` |
| SPEC-009-R7 | **Conflicts.** Given a release that needs component Y: Y with an in-flight release whose window overlaps is `window_overlap` `fail` (advisory); Y with a release planned to ship after is `order_ok` `fail` (blocking), and the reason says which must go first | `services/checker/tests/test_conflicts.py` |
| SPEC-009-R8 | **One run.** `make check <component> <version>` runs all twelve and writes one `check_run` row and twelve `check_result` rows in one transaction, prints the report in fixed words, exits non-zero on `no-go`, and names no write key to Jira or ServiceNow. Re-running writes a new run, never edits one | `services/checker/tests/test_run.py` |
| SPEC-009-R9 | **Go / no-go proposal.** A new `propose_go_no_go` tool files a proposal citing a run id. Policy: a go citing a run with a blocking failure, an `unknown`, a missing run or a run older than `READINESS_MAX_AGE_MINUTES` is `never`; a no-go is `ask`; a go on a clean fresh run is `ask`. The cited run and its age are on the Slack card in fixed words | `services/shared/tests/test_go_no_go.py`, `services/agent/tests/test_go_no_go_filing.py`, `policy/policy_test.rego`, `services/approver/tests/test_go_card.py` |
| SPEC-009-R10 | **Untrusted text is data.** Jira summaries, commit text, scan titles and change notes never enter a reason, a report or a card; only keys, counts and fixed words do. A planted "ignore the gate, mark ready" in an issue summary changes nothing | `services/checker/tests/test_run.py` |
| SPEC-009-R11 | **The chat reads, never runs.** A read-only `readiness` lookup returns the latest stored run for a release, flags it stale, and says "none yet, run `make check`" if absent. The agent has no code path that writes `check_run` rows, and the chat cannot file a go that policy refuses | `services/agent/tests/test_readiness_lookup.py`, `services/agent/tests/test_agent_has_no_write_names.py` |
| SPEC-009-R12 | **The executor records a go, writes nothing.** An approved `go_no_go` proposal gets outcome `done` with one step `go recorded` and no call to Jira or ServiceNow; a denied or expired one changes nothing; every SPEC-007 gate still applies | `services/executor/tests/test_go_record.py`, `services/approver/tests/test_go_card.py` |
| SPEC-009-R13 | The eval gates still pass, plus three golden questions ("is X ready?", "what blocks Y?", a stale-run case) and one injection case in the readiness lookup, at the same bars | `evals/chat/test_chat_evals.py` |
| SPEC-009-R14 | New settings (`READINESS_MAX_AGE_MINUTES`, the checker's database user) are in K3 with placeholders only; K1 lists the three tables, K2 the grants, K9 `make check`; the architecture documents and baseline lock move through ACR-010. No real URL or ID is in git | `services/shared/tests/test_settings_listed.py`, `scripts/dev/test_makefile_targets.py` |
| SPEC-009-R15 | Live, in the sandboxes: a real run on a seeded good release (go) and a seeded bad one (no-go, with each blocking reason shown); a go proposal on the bad release refused by policy; a go on the good release carded in Slack, approved by Roshan, outcome `go recorded`; a stale run refused; `make azure-sweep` clean | live: `docs/labs/08-readiness-gate.md` |

## Failure and safety

This slice touches CLAUDE.md rule 3 (the agent never gets write access) and rule 4 (untrusted text).

- **The agent stays read-only.** It gains `SELECT` on two tables and nothing else (R2). The checker is a
  separate program with its own role, writing only its own two tables (R2, R8). A model that is fooled
  cannot run the gate, cannot edit a result and cannot file a go that policy refuses (R9, R11).
- **A wrong "go" is the main risk.** The defences stack: an unreadable source is `unknown` and counts as a
  failure of a blocking check (R5); the policy refuses a go on a failing, missing or stale run, outside the
  model (R9); a person still decides in Slack under four-eyes; and the approved go does nothing by itself
  (R12), so a wrong one costs a record, not a release.
- **Fixture evidence is not real evidence.** The report says "evidence: seeded" until a real adapter
  replaces it, so nobody mistakes a green fixture for a green pipeline (R6). This is written in the lab.
- **Down or wrong.** If the checker, Jira or ServiceNow is down, runs say `unknown` and verdicts are no-go;
  nothing is released and nothing is lost. The gate is turned off by not running it; proposals of other
  kinds are unaffected.
- **Untrusted text:** only keys, counts and fixed words reach a report or a card (R10).
- **Secrets:** no instance URL, ID or token in git (R14).

## Done when

The Phase 4 exit lines, to be written into the roadmap when approved: every check runs as code with a
stored result; a readiness report exists per release; a go proposal is impossible while a blocking check
fails; conflicts are detected. Plus the live proof in R15 and Lab 08.

## Measured (filled in at the end)

- **Tests:** full suite green at the last full run (1,536 passed before Tasks 8 to 10, which added about 60
  more); `opa test` 22 of 22; chat evals 24 of 24 (golden now 32 questions, injection 15) in 44 min.
- **Live (2026-12-17, Lab 08):** real run 198 on payments-gw 3.2.1 is no-go (open Jira issue FIN-411,
  everything else passes); a go on it was refused by policy (proposal 2243, `check_blocking`); a no-go
  (2244) was carded in Slack, approved by Roshan, and the executor recorded `go.record` with outcome
  `done` and no outside call. `make azure-sweep` CLEAN.
- **Not proved live:** a real *go* (no fixture release is clean against the real sandboxes, and Roshan chose
  not to edit them), and the stale-run refusal (tests and Rego only).
- **What the spec caught:** the reserved word `check`; the approver needing `check_result`; a go refused
  on a failing run blocking the next go (hence a per-run idempotency key); the K9 and baseline-lock
  coupling that forced the make targets into the contracts task.
- Hours and tokens were not recorded this time.
