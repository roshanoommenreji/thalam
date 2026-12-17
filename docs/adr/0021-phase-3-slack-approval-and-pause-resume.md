# ADR-0021 — Phase 3, slice 2: a person approves in Slack, and the chat that asked waits for the answer

- **Status:** Accepted
- **Date:** 2026-12-17 (decisions dated 2026-12-17, in [SPEC-008](../specs/SPEC-008-phase-3-slack-approval-and-resume.md))
- **Deciders:** Roshan (approved SPEC-008 as written, including the defaults in questions 6 to 13 and the contracts change ACR-009)
- **Story:** THL-4 · built on one branch and merged once, at the end · the contracts that now describe
  it are K1, K2, K3 and K9 ([ACR-009](../../blueprint/changes/ACR-009-slack-approval-and-resume.md), ARCH-2.6)

## Context

1. **SPEC-007 left a person deciding in a terminal, and a chat that forgot its proposal at once.** A
   release manager decides in Slack, where the work already is, and wants the chat that asked to say
   what happened.
2. **[CLAUDE.md rule 3](../../CLAUDE.md) still holds.** The agent files; a person decides; the executor
   alone writes. Slack must not become a way around any of that, and a hostile Jira description, chat
   message or Slack message must not be able to steer a decision.
3. **Slack calls us back.** A click arrives as an event. A public address for it would be a new thing to
   defend; the project has none.
4. **The cost ceiling still applies** ([ADR-0013](0013-cost-ceiling-1500-inr.md)). Slack's free tier is
   enough, and nothing is added to Azure.

## Decision

1. **A separate `approver` program holds the Slack tokens and nothing else.** It runs as the Postgres
   role `thalam_approver`, has no model, no Jira or ServiceNow credential and no executor code, and a
   test fails if that changes. A leak of the approver exposes a Slack bot, not a write key; a leak of the
   executor exposes no Slack token.
2. **Socket Mode, outbound only.** The approver opens the connection; Slack sends clicks down it.
   No port is opened, no address published (Kaval ADR-0026). A test fails if the approver names a
   server.
3. **One decision code path.** The rules for deciding (open, unexpired, not already decided, four-eyes)
   moved from `make decide` into `thalam_shared.decisions`, and both the terminal and a Slack click
   call it. There is no second, laxer way in.
4. **Who may decide is a list in `.env`, and the filer may not.** `SLACK_APPROVERS` maps Slack user IDs
   to the identity string `proposal.filed_by` holds. Four-eyes is on by default; `APPROVAL_FOUR_EYES=off`
   is honoured only when `THALAM_ENV` is `local`, and a decision made that way carries the reason
   `…; four-eyes off`. One person may hold several identities (`U123=login+object-id`), because the web
   chat files under the Entra object id and the terminal under the OS login.
5. **What the approver has said is a table, written after Slack accepted it.** `approval_notice` is
   append-only and unique on proposal and kind, so a restart never repeats a card or a reminder. If the
   process dies between Slack accepting a message and the row being written, that one message may be
   sent again, never lost.
6. **A fixed clock, Kaval's:** a card at once, a reminder at 15 minutes, a louder message at 30 and an
   expiry at 240, all from the database's `now()`. After downtime only the latest due step is sent, not
   a backlog.
7. **Every word is ours.** The card, the reminders and the resumed chat message are fixed sentences with
   a validated component, version and proposal number. Nothing from Slack, a person, Jira or
   ServiceNow is put in one. A click contributes three strings: the Slack user ID, the button, and a
   proposal number that must match a pattern; the card to edit is found from our own records, not from
   the click.
8. **The chat pauses with `interrupt()`.** After the agent files a *new, non-refused* proposal, the
   graph stops itself on the Postgres checkpointer in a node that holds only the `interrupt()` (on
   resume LangGraph runs the node again from its top, so anything above it would run twice). The
   gateway's resumer, which may read `outcome` and nothing more, resumes that thread once with one of
   six fixed outcome words.
9. **A paused thread refuses new questions.** A new question on a paused LangGraph thread quietly ends
   the pause, so the outcome would never reach the chat. The thread says which proposal it waits for
   and offers another thread.
10. **`make executor-watch`** runs the SPEC-007 executor live every ~15 seconds until stopped, so an
    approval becomes a Jira version and a ServiceNow change within seconds. It refuses to start in
    dry-run (which would write a `would_do` row on every pass). Every SPEC-007 gate applies on every
    pass.
11. **The web chat can file.** The gateway builds the chat with the proposal store, so a proposal filed
    there is under the signed-in person and pauses as above; a read-only route returns what the resumed
    chat said, keyed by the signed-in account.

## What the build taught

- **The pause had to be proved before it was designed around.** A spike on LangGraph 1.3.2 with the
  Postgres checkpointer showed a separate process resuming a paused thread, the interrupted node
  running again from its top, and a second resume changing nothing. The design then needed no fallback.
- **A new question cancels a pause.** Found while building the resumer, not in the spike. It would have
  made the feature work in every test and lose the outcome the first time a person typed again; hence
  decision 9.
- **The web filer could approve their own proposal.** The allow-list named a login, and the web chat
  files under an object id, so four-eyes compared two names for one person. Decision 4's `+` joins
  them.
- **A fixture name is shared across a whole test tree.** The approver's test fixture was called `world`,
  as the gateway's is; the later plugin silently replaced the earlier one and 28 gateway tests failed
  for no visible reason. It is `desk` now.
- **A refused click still needs a record.** That needed a grant: `INSERT` only on `audit_event` for the
  approver, so a click by someone off the list leaves a row and the approver cannot read the trail back.

## Alternatives rejected

- **The executor posts the cards.** It would hold a Slack token beside the write keys.
- **The web gateway receives Slack's HTTP callbacks.** Needs a public address. Socket Mode needs none.
- **A `status` column on the proposal, updated as cards go out.** Breaks "append-only and nobody edits".
- **Let a click carry the proposal's details.** A click that says what to approve can be forged; this
  one carries only a number and everything else is looked up.
- **Trust the Slack display name.** Only the user ID is used, matched against the list.
- **Turn four-eyes off with a flag in any environment.** It is honoured only when `THALAM_ENV` is
  `local`; elsewhere the setting is ignored and the program says so.
- **Resume by writing the outcome into the chat state from the executor.** That gives the executor a
  second job and a second writer; the resumer reads, and the graph decides what to say.

## Consequences

- One table, three new grants (the approver's `approval_notice`, `execution` and `audit_event`; the
  agent's read of `outcome`), seven new setting names and two make targets. `make migrate` and
  `make db-roles` must be re-run.
- `make approver` posts to a real Slack channel and `make executor-watch` writes to the sandboxes, so
  both are on the `ask` list and each needs a go.
- The Jira write token expires on 2026-12-21; the executor will then record `unauthorized` until it is
  replaced.
- Cost: ₹0.
