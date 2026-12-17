# ADR-0023: Phase 5, release notes where code decides what the model may say

- **Status:** Accepted
- **Date:** 2026-12-17 (decisions dated 2026-12-17, in [SPEC-010](../specs/SPEC-010-phase-5-release-notes-and-calendar.md))
- **Deciders:** Roshan (approved SPEC-010 as written, including the defaults in questions 5 to 11 and the
  contracts change ACR-011)
- **Story:** THL-6 · built on one branch and merged once, at the end · the contracts that now describe
  it are K1, K2, K3 and K9 ([ACR-011](../../blueprint/changes/ACR-011-release-notes.md), ARCH-2.8)

## Context

1. **A note that cannot be traced is a guess.** A release manager writes the same facts up three times,
   and a model is good at the wording and bad at being right about numbers, versions and ticket keys.
2. **There is no real Git host here.** The merged pull requests behind the fixture company's releases do
   not exist anywhere. Pretending otherwise would make a fixture look like a changelog.
3. **[CLAUDE.md rules 3 and 4](../../CLAUDE.md) still hold.** The agent never writes; Jira summaries and
   pull-request titles are data, not instructions.
4. **The cost ceiling still applies** ([ADR-0013](0013-cost-ceiling-1500-inr.md)), and only the pick may
   use the hosted model (SPEC-004-R4).

## Decision

1. **Facts first, words second.** A note is built from facts: one Jira issue or one merged pull request,
   each with an id (`jira:FIN-411`, `pr:payments-gw#212`), a capped title and a status. The model rewrites
   facts into sentences and says which ids each sentence came from. It adds nothing.
2. **Code is the judge.** A pure function accepts a line only if it cites, every cite is in the fact set,
   and it holds no ticket key, version, number, link or markup that is not in what it cites. Its answer is
   a fixed word, so a reason can be stored and shown. It cannot catch a wrong claim made of allowed words,
   so a refused line is not repaired: it is replaced by a **template line** built from the fact, and every
   fact no kept line covers gets one. A draft is always complete and never ungrounded.
3. **Uncited lines cannot exist.** A line's cites are stored in their own table with a database pattern
   (a Jira issue, a pull request, or a readiness run, `check:198`, with `check:none` for "looked, found
   none"). The CAB summary's header cites the readiness run, so even that line has a source.
4. **Three audiences from one draft.** Engineering sees everything with ids. Customers see no internal
   fact, key, pull-request number or component name, and a line that loses its meaning without them is
   dropped. The CAB sees the readiness verdict and change first, then what is still open.
5. **Stored, not published.** A draft is rows in Postgres, written under its own role (`thalam_noter`) by
   `make notes`. The agent role may only read them. Publishing is a later slice through a proposal and the
   executor, so rule 3 is untouched.
6. **Seeded pull requests, local model.** The pull requests are seeded behind a `Sources`-style table and
   every draft says so. The noter asks the local model only: it holds no hosted key and writes no
   `model_call`, so SPEC-004-R4 stands.
7. **One calendar function.** The iCal feed and the weekly digest are pure functions of the release graph
   in `thalam_shared`, so `make calendar` and the chat's "what is going out this week?" cannot disagree.
   Events are all-day, UIDs are stable, text is escaped and folded per RFC 5545.

## Consequences

- A note is dull on purpose: template lines read like a list. The model's value is rewording, and it is
  kept only when it passes.
- Grounding is a floor, not a guarantee. A person still reads the CAB summary. The draft says how many
  lines fell back so a high fallback rate is visible.
- ServiceNow change windows are not in the feed: the graph does not store them, only the checker reads
  them. Adding them means a table or a read, which is a later slice.
- Customer notes depend on the `[internal]` title marker until Jira has a real field for it.
