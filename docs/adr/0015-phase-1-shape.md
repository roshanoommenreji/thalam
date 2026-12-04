# ADR-0015 — Phase 1 shape: Postgres alone, history written once, answers from a terminal

- **Status:** Accepted (Roshan approved SPEC-002's answers on 2026-11-23; the later decisions
  below carry their own dates)
- **Date:** 2026-11-23
- **Deciders:** Roshan ([SPEC-002](../specs/SPEC-002-phase-1-release-graph.md), open questions
  1–7, and the amendments of 2026-11-28 and 2026-11-30;
  [ACR-003](../../blueprint/changes/ACR-003-loader-contract-text.md), 2026-12-03)
- **Story:** THL-39, written at SPEC-002 plan Task 12 on 2026-12-03 · builds on
  [ADR-0004](0004-llm-observability-otel-and-langfuse.md),
  [ADR-0010](0010-ai-dlc-spec-driven-workflow.md) and [ADR-0011](0011-phase-0-shape.md)

## Context

Phase 1's roadmap list was bigger than its exit gate. The gate is one question, "what must ship
before `cart-api 2.3`?", answered from the database with no model. Writing SPEC-002 turned up
these facts:

1. Nothing in the gate calls a model, yet the roadmap put Ollama and Langfuse in Phase 1.
2. Self-hosted Langfuse needs ClickHouse, Redis and object storage (ADR-0004).
3. The laptop has 15.7 GB of RAM, and Docker gets 7.6 GB of it.
4. The laptop is x86. Building an image on it would mean emulated arm64 builds (CLAUDE.md rule 2).
5. Backstage's `dependsOn` carries no versions. "Which version must ship first" cannot come from
   the catalog alone.
6. Phase 6's DORA metrics (lead time, change failure rate) need the time of every state change.
7. Phase 2's 20 golden questions will ask about the same company the fixture describes. The
   sandbox Jira site's bot token can only read (`read:jira-work`, Lab 00), so it cannot load test
   data into Jira.
8. The requirement check failed this spec while it was still a Draft, on 17 "Proved by" paths,
   because the tests it named were not written yet.

## Decision

**SPEC-002's open questions, answered by Roshan on 2026-11-23:**

1. **Lean scope.** Compose runs Postgres only, and Alembic creates the seven release-graph tables.
   Ollama and Langfuse move to Phase 2, their first user. Every other table arrives with the
   phase that uses it.
2. **A read-only query library and a CLI** on the laptop: `make ask`. No gateway, so no image to
   build.
3. **"Must ship before" is version-aware.** Each release declares the upstream version ranges it
   needs. The answer follows them transitively, skips what prod already satisfies, and reports an
   unmet need as a blocker.
4. **The fixture company is files** under `evals/company/`, with Jira data in Jira's own REST
   shape (Context 7). Phase 2's golden questions ask about the same company, and Phase 2 seeds
   the sandbox Jira site from these files with Roshan's own token.
5. **Append-only, as in Kaval.** The catalog tables mirror the catalog, and a component that
   disappears is retired, never deleted. Releases and their needs are written once. Every state
   change or re-plan is a new event row.
6. **The graph reasoning is pure Python** over one read of the rows: stdlib `graphlib` for order
   and cycles, `packaging` for version ranges.
7. **The requirement check lets a Draft or Approved spec name proof files** that do not exist
   yet (SPEC-001-R8, amended; Context 8). From Built, a missing file fails as before.

**Two choices made in Construction (THL-30 and THL-31, 2026-11-27):**

8. **The role grants enforce "written once".** `thalam_loader` may add rows to `release`,
   `release_need` and `release_event` but never change or delete one, and may never delete or
   rename a component.
   `thalam_reader` may only SELECT, and logs in read-only. A bug in the loader cannot rewrite
   history, because Postgres refuses it.
9. **`release_event` holds both state changes and re-plans.** A release's current state and
   window are its latest event of each kind, so DORA's metrics and the slippage read come from
   these rows without a backfill.

**Decided later, each by Roshan:**

10. **A lower version ships first** (SPEC-002-R11, 2026-11-28, THL-32). A lower in-flight version
    of a component ships before a higher one. Without the rule, a hotfix `1.9.1` that needs
    something in flight was listed after a `1.10.0` that needs nothing, and prod went backwards.
    If the rule creates a loop (`1.9.1` needs X, and X needs `1.10.0`), it is reported like any
    other loop.
11. **Retire with history** (2026-11-30, THL-35; SPEC-002-R4, R6 and R8 amended). A component that
    leaves the catalog is retired and keeps its releases, their needs and their events. The
    history check covers only components still in the catalog. A component may leave only when
    none of its releases is in flight, because no manifest can cancel a release of a component
    that is gone.
12. **The two commands keep their own exit codes** (2026-12-03,
    [ACR-003](../../blueprint/changes/ACR-003-loader-contract-text.md)). Aligning them was offered
    and declined by Roshan (option A): two commands, each with its own codes, both recorded.
    ACR-003 records no other reason. The cost: exit 3 means "the database failed" for the loader
    behind `make load`, and "answered, with blockers" (or a loop) for `ask` behind `make ask`. A
    caller must know which command it ran. Both sets are in Lab 01 and in the contracts K7 and K8.
13. **Phase 1's live contracts are frozen in `blueprint/`.** `blueprint/` holds Thalam's live
    contracts (K1 to K11) and architecture, frozen by a lock file (`blueprint/BASELINE.lock`).
    Melam is the adopt pilot that wrote them, and an ACR is the change request a frozen file
    needs. The pilot froze them as ARCH-1.0 on 2026-11-29. ACR-001 to ACR-003 brought them in line
    with the code on `main`, and the lock is now ARCH-2.0 (2026-12-03). Changing what a contract
    says, such as an exit code, a grant or a file rule, needs an ACR first, merged by Roshan.

## Alternatives rejected

- **The full stack and every table now.** Langfuse's ClickHouse, Redis and object storage would
  share Docker's 7.6 GB for no Phase 1 user, and tables with no reader until Phases 2 to 4 would
  be guesses.
- **A gateway in Phase 1.** It needs an image, so emulated arm64 builds, for a question a
  terminal answers.
- **Component-level blocking.** "`cart-api` needs `pricing-svc`" cannot say which version. A
  version range can say that prod already satisfies the need.
- **Seeding the sandbox Jira now.** The gate does not need it. Phase 2 seeds it with Roshan's own
  token, never the bot's.
- **Recursive SQL, or networkx.** Recursive SQL puts the logic where every test needs Postgres.
  networkx is a large dependency for what `graphlib` already does.
- **Merging the spec with the code, or placeholder tests,** to get past the requirement check. The
  first removes Inception's review gate; the second proves nothing.
- **Written-once enforced in the loader's code alone** (decision 8). The bug it must survive
  lives in that code.
- **A state column updated in place** (decision 9). It loses the times DORA needs.
- **Ordering by needs alone** (R11). It let prod go backwards.
- **Refusing to retire a component with releases.** With R4 and R6 as first written, a component
  with any release could never leave the catalog.
- **Aligning the two commands' exit codes.** Offered and declined by Roshan (ACR-003, option A).
- **Making the code match the contracts' old text.** Rejected in ACR-003: that text described a
  loader that missed back-dated events and could not retire a component with releases.

## Consequences

- **Phase 2** adds Ollama, Langfuse and `audit_event`, and compose gains the first two.
- **Phase 3 must revisit `release.jira_version_id`.** It is written once, so a NULL can never
  become a value after the first load, and a late Jira version fails the load with a clear
  message. The executor creates Jira versions after a release is planned, so Phase 3 needs a
  rule for it.
- **Real catalogs need a rule for `resource:` dependencies** before Phase 2 reads one. Phase 1
  reads only `component:` targets, and refuses any other kind.
- **A retired component's Jira versions must leave `versions.json`,** or the load says the version
  "names no release". That is fine for the fixture. A real Jira keeps archived versions, so
  Phase 2 needs a warning mode.
- **The stored range text depends on how `packaging` spells a range.** If an upgrade changed that
  spelling, every multi-part need would read as "needs differ" and the load would stop. A
  canonical join of our own would remove the dependency.
- **`load_graph` and a reused session.** `load_graph` reads `component` and `dependency` as plain
  columns, but `release`, `release_need`, `release_event` and `calendar_window` as ORM objects.
  `load()` updates `calendar_window` with a bulk statement, which does not refresh an ORM object
  already in the session. `make ask` opens a new session, so nothing is stale today. A Phase 2
  caller that loads and then reads in one session must use Core selects, `populate_existing`, or
  a new session.
- **After a retirement, the database's graph differs from the file-built one,** as SPEC-002-R8
  says. Its test runs on a company that has retired nothing.
- **Scripts read each command's own exit codes.** `make` turns any failure into its own 2, so
  they read them from `python -m thalam_collector` and `python -m thalam_shared.ask`.
- **A contract change costs an ACR.** That is slower than editing code, and it is the point: the
  frozen text and `main` cannot drift apart silently.

## Revisit if

- The graph no longer fits in memory in one read (thousands of components).
- Langfuse Cloud's free tier replaces self-hosting (ADR-0004).
- One caller, a script or the Phase 2 agent, runs both commands and must tell their exit codes
  apart (decision 12).
