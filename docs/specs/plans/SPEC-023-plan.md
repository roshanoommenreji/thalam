# SPEC-023 plan: publish notes through the executor, and change windows in the feed

Spec: [SPEC-023](../SPEC-023-phase-5-publish-notes-and-change-windows.md). Test first, in this order.

## Done

- **R5 change windows in the feed.** `ical.ChangeWindow` and `ical.change_events` (a plain change number and a
  window that parses become an event; anything else is a gap), `digest.week(..., no_window)`, and
  `thalam_noter.feed --change-windows` / `make calendar CHANGES=1` reading the read-only ServiceNow account.
  Question 4 was amended: the checker does not store the window, so the feed reads it. Tests:
  `services/shared/tests/test_change_windows.py`.

## To do (the publish path, modelled on SPEC-011's close proposal, which touched about 60 files)

1. **Proposal kind (R1, R6).** `thalam_shared.proposals.PublishNotes(component, version, notes_id, digest)`; kind
   `publish_notes`, step `jira.publish_notes`; idempotency per notes row. Migration 0011: the `proposal.kind`
   check, a `notes_id` column (FK `release_notes`) and its check, in the way 0009 did for `watch_run_id`.
   K1 and K2 contracts, `db-roles.sql` (executor may read notes), ACR-022, lock bump.
2. **Policy (R1).** `policy.rego`: class `ask` for `publish_notes`, with a Rego test; `thalam_shared.policy`
   mirror. Four-eyes already applies to every kind (R6 proof: `test_four_eyes_publish.py`).
3. **Agent (R1, R4).** `thalam_agent.proposals` sink, a `propose_publish_notes` lookup in `menu.py`
   (in `PROPOSALS`, so the release must be spelled out), its `_propose_publish` in `lookups.py`, golden and
   injection questions; the agent still holds no write (the no-write-names test).
4. **Approver (R6).** A card for the new kind in `card.py` and `store.py`; the card shows the release and the
   draft's hash, never the draft text.
5. **Executor (R2, R3).** `run.py` dispatch; `steps.py` and `jira_write.py`: re-read the stored draft, refuse if
   its hash differs from the proposal's, if it is older than the notes age limit, or if it was the template
   fallback without saying so; then `PUT` the customer notes to the version's description, escaped and capped
   (a template in `proposals.py`, no free text from Jira). A refusal and a failed write are recorded outcomes.
6. **Live (R7).** One staging session with SPEC-022's live check: file, approve and see the notes on a sandbox
   version, then edit the draft and see the second publish refused. Lab 22.
7. **Close.** Journal, README, ROADMAP Phase 5 box, vault, dashboard, `make azure-sweep`.
