# ACR-022: publish customer notes through the executor, and change windows in the feed (SPEC-023)

| Field | Value |
|---|---|
| Kind | minor; one proposal kind, one execution step, two columns, one read grant, one make-target option |
| Version | ARCH-2.18 → ARCH-2.19 |
| Affects | K1, K2, K9, `blueprint/BASELINE.lock` |
| Impact | `proposal.kind` gains `publish_notes`; `execution.step` gains `jira.publish_notes`; `proposal.notes_id` and `proposal.notes_hash` (migration 0011); `thalam_executor` may `SELECT` `release_notes` and `release_note_line`; `make calendar CHANGES=1`. No new role, setting, table or Azure resource. No cost |
| Status | approved (Roshan, 2026-12-25, with SPEC-023) |

## Why

Phase 5 left two things open: nothing published the notes, and the calendar feed could not show ServiceNow
change windows. See [SPEC-023](../../docs/specs/SPEC-023-phase-5-publish-notes-and-change-windows.md).

## Change

**K1:** revision `0011`, as above. A `publish_notes` proposal names its draft by number and by a sha256 of the
draft's customer lines.

**K2:** the executor reads the draft again when it writes. Rule 3 is unchanged: the agent only files the
proposal; the executor is the only writer and holds the only write token, and the write is one Jira field
(the version's description) that the executor's existing token already allows.

**K9:** `make calendar CHANGES=1` reads each release in flight's change window with the read-only ServiceNow
account (`SERVICENOW_READ_*`, already named in K3). No new target.

## What does not change

The policy class stays `ask` and four-eyes applies. The agent's grants do not change. No new secret.

## Rollback

Drop the two columns and the two check words (the migration's downgrade), remove the executor step and the
read grant. A version description already written stays; a person can edit it in Jira.
