# Lab 22: publishing the approved customer notes, and change windows in the feed

> **Status 2026-12-25:** SPEC-023 R1 to R6 are proved by tests. The tests for R2, R3 and R6 need a
> database, so CI's `test` job runs them. R7, the live proof on the sandbox, is written at the end once a
> staging day has run it.

What this proves: the chat can ask for a release's customer notes to be published, but only a person's
approval and the executor can write them. At the moment of writing the executor reads the draft again and
refuses it if it changed or went stale. The calendar feed also shows each release's ServiceNow change
window. [SPEC-023](../specs/SPEC-023-phase-5-publish-notes-and-change-windows.md),
[ACR-022](../../blueprint/changes/ACR-022-phase-5-publish-notes-and-change-windows.md).

## The path

```
chat: "publish the customer notes for payments-gw 3.3.0"
   -> agent files proposal publish_notes   (draft number + sha256 of its customer lines; class ask)
   -> Slack card names the draft and the start of the hash
   -> a person other than the filer approves (four-eyes)
   -> executor: policy again, re-read the draft, same hash? young enough? same release?
        -> PUT the customer lines to the Jira version's description    (the only write)
        -> otherwise outcome "refused", nothing is called
```

## Why a hash

Approving a proposal approves *something*. A draft is never edited, but a newer one can exist, and the rows
could in principle be changed by the one role that writes them. The hash ties the approval to the exact
words, so "approved" cannot quietly turn into "published something else". The text written is built by
`notes_description`: a fixed header, one plain bullet per line, control and format characters removed, a
line cut at 400 characters, the whole held to 4,000 bytes, and a fixed sentence when any line is template
wording.

## Reproduce it

Without a database (the proposal, the hash, the template, the feed, the policy):

```
uv run pytest services/shared/tests/test_publish_proposal.py services/shared/tests/test_change_windows.py services/agent/tests/test_propose_notes.py services/approver/tests/test_publish_card.py -q
make policy-test
```

With the real roles (CI runs them; locally they need `make db-up` and `make db-roles`):

```
uv run pytest services/executor/tests/test_publish_notes.py services/shared/tests/test_four_eyes_publish.py -q
```

The feed with change windows (needs the read-only ServiceNow account in `.env`):

```
make calendar CHANGES=1
```

A release with no usable window is named in the digest under "No change window found for". A change number
that is not plain letters and digits, or a window that ends before it starts, is treated as a gap, not
written into the calendar.

## Live check on the sandbox (SPEC-023-R7)

Not run yet. It needs a staging day: file a publish for a sandbox version through the chat, approve it in
Slack as a second person, see the description change in Jira, then edit the draft (`make notes` again)
and show a second publish of the old draft is refused. Recorded here when done.
