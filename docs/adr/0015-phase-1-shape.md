# ADR-0015 — Phase 1 shape: Postgres only, seven tables of two kinds, and answers with no model

- **Status:** Accepted
- **Date:** 2026-12-03 (the decisions are dated below, from 2026-11-23 to 2026-12-03)
- **Deciders:** Roshan ([SPEC-002](../specs/SPEC-002-phase-1-release-graph.md): open questions 1–7
  on 2026-11-23, the amendments of 2026-11-28 and 2026-11-30, and the loader and `ask` exit codes
  on 2026-12-03)
- **Story:** THL-39 · built in PRs #16–#21, #24, #25, #30, #32, #35, #36 and #39 · the contracts
  that now describe it are K1, K2, K5–K8 (ACR-001 to ACR-003)

## Context

Five things shaped Phase 1. The first three came out of SPEC-002's Inception (THL-27, PR #13):

1. The roadmap's Phase 1 list was bigger than its exit gate. "What must ship before `cart-api 2.3`?"
   needs no Ollama and no Langfuse, and self-hosted Langfuse needs ClickHouse, Redis and object
   storage. The laptop has 15.7 GB of RAM and Docker gets about 7.6 GB of it.
2. The laptop is x86. Building an image here means emulated arm64 builds (CLAUDE.md rule 2).
3. Backstage's `dependsOn` carries no versions, yet the question is about versions.
4. Phase 6's DORA metrics (lead time, change failure rate) and the slippage read need the time of
   every state change, and Kaval's spine is append-only ([ADR-0002](0002-inherit-kavals-stack-and-conventions.md)).
5. Rule 3 says the agent never writes, and rule 4 says catalog and Jira text is data. Phase 2's
   agent will read these tables, so a bug in whatever fills them must not be able to rewrite
   history, and nothing may print what a person wrote.

## Decision

Decisions 1–5, 9 and 14 are Roshan's seven answers of 2026-11-23. Decisions 6–8 and 10 were made in
Construction. Decisions 11–13 are his rulings after that.

1. **Lean scope** (question 1; PRs #17, #18). `compose.yaml` runs Postgres only, with the pgvector
   image pinned by digest, bound to 127.0.0.1, and the same digest in CI. Seven tables: `component`,
   `dependency`, `release`, `release_need`, `release_event`, `release_item` and `calendar_window`.
   Ollama, Langfuse and the other tables arrive with the phase that uses them.
2. **A query library and a CLI, no gateway** (question 2; PR #36). `make ask` is the interface, so
   there is no image to build and rule 2 is not touched.
3. **"Must ship before" is version-aware** (question 3; PRs #18, #20). Each release declares the
   upstream versions it needs, as a range using only `>=`, `>`, `<=`, `<`, `==` and `!=`, in
   `release_need`. `dependency` is a plain edge. The answer follows needs transitively, skips what
   prod already satisfies, takes the lowest in-flight release that satisfies a need as a step, and
   reports a need that nothing satisfies as a blocker.
4. **The fixture company is files** (question 4; PR #30): `evals/company/`, with Jira data in
   Jira's own REST shape. Phase 2 seeds the sandbox Jira from them, and its golden questions ask
   about the same company.
5. **Two kinds of table** (question 5; PR #18).
   - **Mirrors** (`component`, `dependency`, `release_item`, `calendar_window`) are made to match
     the files on every load. A component that leaves the catalog is retired, never deleted.
   - **Written once** (`release`, `release_need`, `release_event`) only gain rows. A state change or
     a re-plan is a new `release_event` row, so the current state and window are the latest events
     and Phase 6 needs no backfill.
6. **The grants enforce it** (Construction; PR #19). `thalam_reader` can only `SELECT`, logs in with
   `default_transaction_read_only = on`, and has no temp tables. `thalam_loader` may `INSERT` into
   the written-once tables and nothing more there, and may `UPDATE` only five columns of
   `component`, never its name. The code review found that a loader able to rename components could
   move a release to another component, so "cannot change history" would have been false.
7. **`release_event` holds both state changes and re-plans** (Construction; PR #18), unique on
   `(release_id, at)`, so every event is later than the one before it whatever its kind.
8. **A load checks everything, then writes in one transaction** (Construction; SPEC-002-R6 and R7;
   PRs #32, #39). A problem in any file writes nothing and names the file and field.
   An unknown `dependsOn` target fails the load; it is never skipped. Loads queue behind an advisory
   lock, instants compare in UTC, and a new event dated before the latest stored one is refused.
9. **The graph is pure functions over one snapshot** (question 6; PRs #20, #35). `thalam_shared.graph`
   uses `graphlib` for order and cycles and `packaging` for ranges. `load_graph` reads every table
   as `thalam_reader` in one `REPEATABLE READ` transaction and builds the same `Graph` that the
   files build (SPEC-002-R8).
10. **`ask` calls no model** (Construction; PR #36). It prints only names, versions, ranges, states and dates,
    never free text. Exit codes: 0 answered, 3 answered with blockers or a loop, 2 bad input, 1
    Postgres unreachable.
11. **A lower in-flight version ships first** (Roshan, 2026-11-28; PR #25). Ordering by needs alone
    listed a hotfix `1.9.1` that needs something in flight after a `1.10.0` that needs nothing, so
    prod went backwards. A loop the rule closes is an error that names the releases in it.
12. **A retired component keeps its history** (Roshan, 2026-11-30; PRs #32, #39). A component that leaves
    the catalog keeps its releases, needs and events, and the history check protects only
    components still in the catalog. One guard: it can leave only when none of its releases is in
    flight, because no manifest can cancel a release of a component that is gone.
13. **`make load` and `make ask` keep their own exit codes** (Roshan, 2026-12-03, option A; PR #41).
    Both use 3, for different things: a database error in `load`, "answered with blockers" in `ask`.
14. **The spec check is amended** (question 7; PR #13). A Draft or Approved spec may name proof files
    that are not written yet, so the spec can merge before the code (ADR-0010).

## Alternatives rejected

- **The full stack and all 13 tables in Phase 1.** Ollama and Langfuse are not needed by the gate and
  would add containers to a laptop where every container counts. Each other table waits for its
  phase.
- **A gateway in Phase 1.** It would need an image, which on this laptop means emulated arm64
  builds, for a question a CLI answers.
- **Component-level blocking** ("cart-api needs pricing-svc"). It cannot tell `pricing-svc 1.7.0`,
  already in prod, from `1.8.0`, which still has to ship.
- **Seeding the sandbox Jira now.** Phase 2 does it with Roshan's own token, never the bot's.
- **Recursive SQL or networkx for the walk.** A pure function over one read is tested without a
  database (SPEC-002-R9 to R11), and stdlib `graphlib` already orders and finds loops.
- **A `state` column on `release`, updated in place.** Each update loses the time of the change that
  DORA's lead time and the slippage read need.
- **The written-once rule in loader code alone.** A bug would then break it. Grants are tested on
  real Postgres.
- **Skipping a bad file or an unknown `dependsOn` target and loading the rest.** A dropped edge
  would make "must ship before" silently wrong.
- **Ordering releases by needs alone.** It let a lower version of a component ship after a higher
  one (decision 11).
- **Retiring only components with no releases, or deleting their releases.** The first made a
  component with any release impossible to retire, because its manifest cannot exist once the
  component is gone; the second breaks written-once.
- **One exit-code scheme for `load` and `ask`.** Offered with PR #39 and declined by Roshan.
- **Merging the spec with the code, and placeholder tests.** Either defeats writing the spec first
  (decision 14).

## Consequences

- **Cost and capacity:** ₹0, about 200 MB of RAM. A query reads the whole graph into memory once,
  which holds into the thousands of components.
- **Phase 2** adds Ollama, Langfuse and `audit_event`. Its agent cannot log in as `thalam_reader`
  itself, because rule 3 makes its output a `proposals` row. It needs its own login role, a member
  of `thalam_reader`, with `INSERT` on `proposals` only.
- **Phase 3 must revisit `release.jira_version_id`.** It is written once, and the executor creates a
  Jira version after a release is planned. Today a Jira version that appears after the first load
  fails the load with a clear message.
- **Real catalogs and real Jira need rules before Phase 2 reads them.** Catalog kinds API, System
  and Resource are skipped, and a `dependsOn` without `component:` is refused. Every Jira version
  must name a manifest release, but a real Jira keeps archived versions, so that needs a warning
  mode.
- **Ranges are stored in `packaging`'s canonical spelling** (ACR-003), so `>=2.0.0,<3` reads
  `<3,>=2.0.0`. A `packaging` upgrade that changes the spelling would make a multi-part need look
  changed.
- **A release that keeps a need on a retired component** warns on every load until it is cancelled,
  and is a blocker in every answer until then.
- **Exit code 3 means two things**, by decision 13. The caller must know which command it ran.

**Revisit if:** a query needs more than one snapshot in memory (thousands of components); Langfuse
Cloud's free tier replaces self-hosting ([ADR-0004](0004-llm-observability-otel-and-langfuse.md));
or Postgres moves to a managed server in Phase 7, where Entra logins for the two roles need their
own ADR.
