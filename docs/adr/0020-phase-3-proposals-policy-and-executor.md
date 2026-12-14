# ADR-0020 — Phase 3, slice 1: proposals, one policy file, and a separate executor that starts in dry-run

- **Status:** Accepted
- **Date:** 2026-12-14 (decisions dated 2026-12-14, in [SPEC-007](../specs/SPEC-007-phase-3-proposals-policy-and-executor.md))
- **Deciders:** Roshan ("Yes, approve all of it": the SPEC-007 and SPEC-008 split, questions 2 to 12 and the two new Postgres roles)
- **Story:** THL-4 · built on one branch and merged once, at the end · the contracts that now describe
  it are K1, K2, K3 and K9 ([ACR-008](../../blueprint/changes/ACR-008-proposals-policy-and-executor.md), ARCH-2.5)

## Context

1. **Until now Thalam could only read.** Phase 3 is the first time it may change something outside
   itself: a Jira version and a ServiceNow change for a release.
2. **[CLAUDE.md rule 3](../../CLAUDE.md) says the agent never gets write access.** A model that is
   fooled by text in a Jira description must not be able to reach a write API, by any route.
3. **A write needs a record before and after it.** Who asked, what policy said, who approved, what was
   done and whether it worked must all be readable later, in order, and none of it editable.
4. **The cost ceiling still applies** ([ADR-0013](0013-cost-ceiling-1500-inr.md)). Nothing here may add
   an Azure resource.

## Decision

1. **A four-table append-only chain, Kaval's unchanged:** `proposal → decision → execution → outcome`.
   Nothing is updated or deleted. "Open" is derived from the rows that exist, so no code can reopen,
   edit or hide a decision. Time (expiry) is read from the database clock.
2. **Five Postgres roles, one per kind of actor.** The agent gets `SELECT, INSERT` on `proposal` only.
   `thalam_approver` writes `decision`; `thalam_executor` writes `execution` and `outcome`. The
   process that writes to Jira cannot write its own approval, and the agent cannot see a decision. This
   widens K2 and is the reason for ACR-008.
3. **A proposal holds two validated fields and fixed words, and no text from outside.** The model may
   pick the lookup; code takes the component and version from the question itself, checks both
   against a pattern and the graph, and builds every other word from a template. The same patterns are
   CHECK constraints in Postgres, so a bug in Python still cannot store a surprise. The text sent to
   Jira and ServiceNow is built the same way.
4. **One policy file, run by the real OPA.** `policy/policy.rego` answers `ask` or `never`; there is no
   `auto`, and the Python type cannot hold one. The agent evaluates it to file a proposal, and the
   executor evaluates it again before every step with the graph as it is then, so a release that
   entered a freeze after approval is refused. OPA runs as `opa eval` in a subprocess, from a binary
   pinned and checksum-verified by `make opa-install`, not as a server and not re-written in Python.
   Anything unexpected, including a missing or slow binary, is `never`.
5. **The executor starts in dry-run.** `EXECUTOR_MODE` defaults to `dry-run`: it records `would_do` rows
   and calls nothing, and the proposal stays open. `live` is a deliberate act (`make executor-live`,
   which sits on the `ask` list in `.claude/settings.json`), and I ask Roshan before the first one.
6. **Every executor step is idempotent in the outside system, not only in our tables.** A Jira version
   is looked up by name before it is made; a ServiceNow change by `correlation_id`
   (`<component>@<version>`). A rerun after a failure finishes only what is missing, and a repeat run
   changes nothing.
7. **Failures are a fixed vocabulary.** A step records `unreachable`, `unauthorized`, `rejected`,
   `server_error`, `bad_reply` or `not_configured`, and never a response body, an address or a token.
   Redirects are refused, and a write may only go to `api.atlassian.com/ex/jira/<cloud id>` or an https
   `*.service-now.com` host, so a changed setting cannot send a credential somewhere else.
8. **Approval is permission for now.** A proposal older than four hours is refused and recorded as
   `expired` (`PROPOSAL_EXPIRY_MINUTES`, default 240, at most 1,440).
9. **Approval is from the terminal in this slice.** `make proposals` and `make decide`. The person's
   operating-system login is the stand-in, as [ADR-0016](0016-phase-2-chat-agent-shape.md) did before
   Entra. Slack, reminders, escalation and the graph's `interrupt()` are SPEC-008.

## What the build taught

- **The policy failed open on a missing field.** The first Rego rule was written as
  `not input.step in known_steps`; with no `step` in the input, that expression is undefined, so the
  rule's body held and an empty input looked allowed. The Rego tests caught it. The rules now ask for
  *positive* readability through small helper rules, and `ask` requires it. The lesson is general: in
  Rego, "not X" on a missing value is not "X is false".
- **The agent needed to read `proposal` after all.** The draft said it could only insert. Finding an
  open duplicate needs a `SELECT`, so the role gained that one grant and still cannot see a decision.
  A unique index was the obvious alternative and was rejected: it would also block a legitimate second
  proposal once the first one finished, so the agent dedupes inside the open window under an advisory
  lock.
- **The Table API, not the Change Management API,** writes the ServiceNow change. The instance's
  `itil` user is enough for it, and SPEC-006's seeding already uses it.

## Alternatives rejected

- **The agent calls the write APIs itself, behind an approval flag.** Breaks rule 3: one prompt
  injection away from a write, and the flag is the only guard.
- **One writer role for approvals and execution.** Then a bug in the executor could approve its own
  work. Two roles make "approved by someone else" a fact the database enforces.
- **An OPA server.** A second process to run, secure and keep alive for a few calls a day.
- **The policy in Python.** Two copies would drift, and the Rego tests would then prove nothing about
  what runs. One file, one engine.
- **Update `proposal.status` in place.** Gives a way to rewrite history; "nobody edits" is the point.
- **Go live straight away.** The first run is always a dry-run, and the first live run needs a go.
- **A web approval page.** Slack replaces it in SPEC-008, so building both would be wasted work.

## Consequences

- Four tables and two roles to look after, and nine new setting names (K3). `make db-roles` must be
  re-run after the migration, and the approver and executor passwords live in the git-ignored `.env`.
- One pinned binary (OPA) in a git-ignored folder, and a pin to bump on purpose.
- The sandboxes cannot delete what the executor creates, so [Lab 06](../labs/06-proposals-policy-and-executor.md)
  says how to clean up by hand.
- A person must spell out the component and the version in the question before a proposal is filed. It
  is a little stricter than the read-only lookups, on purpose: a proposal acts, a lookup does not.
- Cost stays at ₹0. Nothing is added in Azure.
