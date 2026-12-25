# SPEC-023 — Publish release notes through the executor, and show ServiceNow change windows in the feed

- **Status:** Approved
- **Roadmap phase / Jira:** Phase 5 (last open item) · THL-6
- **Approved by / date:** Roshan, 2026-12-25, with the defaults for questions 1 to 5

> One page. If it will take longer to review than the code it produces, it is too big: split it or cut it.
> `CLAUDE.md` wins over anything written here.

## Intent

Release notes are drafted and stored, but they only live in Thalam: nobody outside the chat can read them.
Roshan wants an approved set of customer notes to appear on the release itself, written by the executor and
nothing else, and the release calendar's feed to show each ServiceNow change's planned window next to the
freezes. This is the roadmap's last open Phase 5 line.

## Out of scope

- Slack announcements and Confluence pages. Each is its own credential and its own proposal kind; one place first.
- Publishing the feed on the open internet. It stays served by the gateway to signed-in people.
- Drafting. The draft is the SPEC-010 one, with its line-by-line sources; nothing here rewrites it.

## Numbers

No new spend. Publishing is one Jira write per approved proposal, using the executor's existing write scope
(it already creates and releases versions). Data sensitivity: customer notes only, which are already
meant to leave the building; the engineering changelog and the CAB summary stay in chat.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Publish to the Jira version's description field, because the executor already holds that write and no new credential is needed? | Approved (default) | 2026-12-25 |
| 2 | Only the customer notes are published; the engineering changelog and the CAB summary stay in chat? | Approved (default) | 2026-12-25 |
| 3 | A new proposal kind `publish_notes`, class `ask`, four-eyes applies, and the executor refuses if the stored draft changed or went stale (its hash and age are checked at the moment of writing, not only at approval)? | Approved (default) | 2026-12-25 |
| 4 | The feed shows each change's planned start and end as an event named for the change; a change with no window is left out and listed in the digest? **Amended at build:** the checker does not store the window (it only judges it), so the feed reads it with the read-only ServiceNow account when `make calendar CHANGES=1` is run, and says so if ServiceNow is not set up |  Approved (default) | 2026-12-25 |
| 5 | Live proof on the sandbox: one real publish to a sandbox Jira version, on a staging day? | Approved (default) | 2026-12-25 |

## Requirements

Each one is testable. IDs are never reused.

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-023-R1 | The chat can file a `publish_notes` proposal for one release (the release spelled out in the question, like the other proposals). It files and publishes nothing; the policy classes it `ask` | `services/agent/tests/test_propose_notes.py::test_the_chat_files_a_publish_proposal_and_publishes_nothing` |
| SPEC-023-R2 | The proposal carries the hash of the draft it was filed for. At execution the executor re-reads the draft, and refuses if the hash differs, the draft is older than the notes age limit, or the notes fell back to the template without saying so | `services/executor/tests/test_publish_notes.py::test_a_changed_or_stale_draft_is_refused` |
| SPEC-023-R3 | The executor writes the customer notes to the version's description through the same Jira write path as its other steps, escaped and capped; a failed write leaves a recorded failure and changes nothing else | `services/executor/tests/test_publish_notes.py::test_the_notes_are_written_escaped_and_a_failure_is_recorded` |
| SPEC-023-R4 | The agent still holds no write: `publish_notes` appears in the agent's menu only as a proposal, and the no-write-names test still passes | `services/agent/tests/test_agent_has_no_write_names.py` |
| SPEC-023-R5 | The iCal feed shows each ServiceNow change's planned window as an event (RFC 5545 valid), a change with no window is left out and named in the weekly digest, and the freeze events are unchanged | `services/shared/tests/test_change_windows.py::test_change_windows_appear_in_the_feed_and_gaps_in_the_digest` |
| SPEC-023-R6 | Four-eyes applies to the new kind: the filer cannot approve their own publish, and the audit row says who | `services/shared/tests/test_four_eyes_publish.py::test_the_filer_cannot_decide_a_publish_notes_proposal` |
| SPEC-023-R7 | Live on the staging VM, with the sandbox Jira: file, approve, and see the notes on one sandbox version; a second publish with an edited draft is refused | live: `docs/labs/22-publishing-notes.md` |

## Failure and safety

This is a write, so it goes the long way: proposal, policy, a second person, the executor (CLAUDE.md rule 3).
The new risk is publishing something other than what was approved, so the draft's hash is checked when the
write happens (R2), and text from Jira or pull requests is escaped and capped before it is written back
(rule 4). If Jira is down the step fails and says so. It is turned off by removing the kind from the policy.

## Done when

Notes publish through an approved proposal, the feed shows change windows, R7 is run on a staging day, and
ROADMAP's Phase 5 line is ticked; README, journal, vault and dashboard are updated.

## Measured (filled in at the end)

Hours · pages reviewed · defects after merge · tokens used · did the spec catch anything the old way
would have missed?

## Amended at build (2026-12-25)

- **R1, how the chat picks it.** The real small pick model confused a new menu entry with `notes` and made two older lookups worse in CI (5 wrong of 41, allowed 2). So the model is not offered `propose_publish_notes`: a fixed rule in `pick.py` routes a question that *starts* with publish, post, put or send and names notes, and the release must still be spelled out. A question such as "what notes were published?" stays a read. Roshan approved this, 2026-12-25.
- **R2, the hash.** The proposal carries a sha256 of the draft's customer lines (`proposal.notes_hash`), as written in R2.
