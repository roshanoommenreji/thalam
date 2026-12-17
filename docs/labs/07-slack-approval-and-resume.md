# Lab 07 — Slack approval and a chat that resumes

Proves SPEC-008-R16 and, with it, R1 to R13 (the live parts) ([spec](../specs/SPEC-008-phase-3-slack-approval-and-resume.md); shape in
[ADR-0021](../adr/0021-phase-3-slack-approval-and-pause-resume.md)). A person approves or denies a
proposal by clicking a Slack card; the executor acts; the card says what happened.

**Never write here** (CLAUDE.md rule 6): tokens, Slack IDs, channel IDs, workspace or instance names.

**You need:** Lab 06's setup (Postgres, the company loaded, both write accounts), a Slack app with
`chat:write`, Socket Mode and Interactivity on, a bot token and an app-level token (`connections:write`),
the bot in your channel, and in `.env`: `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `SLACK_CHANNEL_ID`,
`SLACK_APPROVERS=<your Slack ID>=<your OS login>` (add `+<Entra object id>` for the web chat).
**Cost:** ₹0.

> **Status, 2026-12-17.** Sections 1 to 4 were run live. Sections 5 to 7 were **not** run live and are
> covered by tests only; they are marked.

## 1. Set up
`make db-up`, `make migrate` (revision 0006), `make db-roles`, `make sandboxes`. Seen: Slack passes with
the new scope. The Foundry line failed because the hosted deployment is parked, as designed.

## 2. A card, a click, an execution
Filed proposal 1547 (payments-gw 3.2.1) as a stand-in filer, so four-eyes let the real person decide. `make
approver` posted the card within seconds. Clicking **Approve** wrote one decision (`approve`, by the
allow-listed login, reason `approved in Slack`). `make executor-watch` then created the Jira version
(the ServiceNow change already existed, so `already_done`), and the approver edited the card to the outcome.

## 3. A Deny
Proposal 1549 (cart-api 2.3.0): **Deny** wrote `deny`, reason `denied in Slack`; one executor pass recorded
outcome `denied` and created nothing; the card was edited to say so.

## 4. Timings and restarts
Restarting the approver after a card was sent posted no second card. With reminder 1, louder 2, expiry 3
minutes, proposal 1548 got a card, one reminder, one `@here` message and an expiry, once each.

## 5. Not run live: an outsider, and four-eyes
A click from a Slack user not on `SLACK_APPROVERS`, and the filer clicking with four-eyes on, are refused
and leave an `audit_event` row (`services/approver/tests/test_clicks.py`).

## 6. Not run live: the chat resumes
A web chat that files a proposal pauses, shows "Waiting for approval of proposal N", and resumes with a
fixed sentence once the outcome is recorded (`test_interrupt.py`, `test_resumer.py`,
`test_propose_web.py`, `waiting.test.tsx`).

## 7. Not run live: `make decide` with the approver down
Covered by `scripts/dev/test_decide_four_eyes.py` and `services/shared/tests/test_decide.py`.

## What went wrong, and what it taught
- A memory-pressure reaper stopped the approver and the first chat-eval run; Finance's Docker containers
  were using the RAM. Stop them first.
- Docker Desktop was down after a session restart, so the approver said "Postgres is not reachable".
  Start Docker Desktop (never Reset: it deletes Postgres).
- Proposals deduplicate for 240 minutes, so a repeat proposal for the same release files nothing (number 0).
  Use a release with no recent proposal.
- A new question on a paused chat thread would silently cancel the pause; it now refuses (ADR-0021).
