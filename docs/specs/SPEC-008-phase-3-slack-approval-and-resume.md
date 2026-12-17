# SPEC-008 — Phase 3, slice 2: Slack approval, reminders and a chat that resumes

- **Status:** Built (live proof partly done: see Lab 07)
- **Roadmap phase / Jira:** Phase 3 · THL-4 (the Phase 3 epic)
- **Approved by / date:** Roshan, 2026-12-17, as written, including the defaults in questions 6 to 13 and
  the contracts change ACR-009

> `CLAUDE.md` wins over anything written here. Drafted through `superpowers:brainstorming` on
> 2026-12-17 ([ADR-0010](../adr/0010-ai-dlc-spec-driven-workflow.md)). This is the second and last slice
> of Phase 3; [SPEC-007](SPEC-007-phase-3-proposals-policy-and-executor.md) built the safe core.

## Intent

After SPEC-007 a release manager files a proposal in the chat and then has to go to a terminal and run
`make decide`, and the chat never learns what happened. This slice moves the decision to where a team
already is. A **Slack card** shows each open proposal with Approve and Deny buttons, nags with a
reminder and a louder message if nobody answers, and says "expired" when the four hours run out. When
the executor records the outcome, the **chat thread that asked resumes** and says what happened. The
agent still only files; a person decides; the executor still alone writes.

```text
chat (web): "propose payments-gw 3.3.0"      [the web gateway can now file proposals, as the signed-in person]
  → agent files the proposal (as SPEC-007), answers "filed, waiting for approval", then pauses the
    thread with interrupt()                    [state saved in Postgres; the paused thread can do nothing]

approver (new small program; Slack tokens + the approver DB role; no model, no write accounts)
  ≤15 s  → posts a card in #thalam-releases: release, version, policy result, who filed it, buttons
  15 min → reminder in the card's thread        30 min → louder @here message        4 h → "expired, nothing
  was done", buttons removed                    (counted from when the proposal was filed)
  click  → is this Slack user on the allow-list? is it the person who filed it (four-eyes)? still open?
         → writes the decision exactly as `make decide` does → edits the card

make executor-watch (live only, every ~15 s)   → the SPEC-007 executor does the two steps, records the outcome
resumer (inside the web gateway, reads outcome only)
  ≤15 s after an outcome → resumes the paused thread once → the chat says approved / denied / expired /
  failed, in fixed words;  the approver edits the card to the final state
```

Slack is only a way to carry a person's yes or no. Nothing about who may act has moved: the agent has no
write access, `thalam_approver` writes decisions and nothing else, and the executor alone writes to Jira
and ServiceNow.

## Out of scope

- **Slack announcements** (release notices, calendar posts): they are writes to Slack and belong to the
  executor in a later phase. This slice posts only approval cards and their follow-ups.
- **A second escalation channel**, a rota, quorum (two approvers) or approval groups. One channel, one
  allow-list. Kaval's optional escalation channel is not carried over.
- **Chatting in Slack** (slash commands, mentions, asking questions there). The web chat stays the place
  for conversations ([ADR-0007](../adr/0007-chat-surfaces.md)).
- **Approving anywhere but Slack and `make decide`.** No web approval page.
- **Other actions** (close a change, release a version, rollback): Phases 4 to 6.
- **Teams.** ADR-0007 says to revisit if the company standard is Teams.
- **Hosting** the approver, the executor watch and the resumer (Phase 7). They run on the laptop, started
  by hand.

## Numbers

- **Cost: ₹0.** Slack's free plan covers one app in one channel; Socket Mode is free; nothing is created
  in Azure, so `guardrails.json` and the budgets are untouched. No model call is added: the card and the
  resumed message are built from fixed words.
- **Volume:** one workspace, one channel, a handful of proposals a day, each with at most five messages.
- **Data sensitivity:** component names, version numbers, a policy word and a Slack user ID. No free text
  from a person, Slack, Jira or ServiceNow reaches a card, a decision or a resumed message (R12).
- **Latency:** a card appears within **15 s** of filing; a click becomes a decision within **3 s**; with
  `make executor-watch` running, the sandboxes show the change within **30 s** of the click; the chat
  thread resumes within **15 s** of the outcome.
- **Timings, counted from when the proposal was filed:** reminder **15 min**, louder message **30 min**,
  expiry **240 min** (the number SPEC-007 already enforces). They must satisfy
  `0 < reminder < escalate < expire`, or all three fall back to these defaults (Kaval ADR-0048).
- **Risks to settle in the first tasks, with the fallback written now:**
  1. **Slack app changes.** The Thalam app has `channels:read` and `groups:read` only. It needs
     `chat:write`, Socket Mode on, interactivity on and an app-level token (`connections:write`). The
     app must be reinstalled. Slack's current steps are checked in the plan before we rely on them.
     Fallback: none needed for the design; only the order of the plan changes.
  2. **`interrupt()` with the Postgres checkpointer** must pause after the answer is shown and resume by
     thread, on the LangGraph version we pin. A small spike in Task 1. Fallback: store "waiting" as a
     flag on the thread and have the resumer append the outcome message without `interrupt()`; the
     requirement (R9) is about behaviour, and the roadmap line would be amended.
  3. **The evals job takes 26 min against a 30-minute limit** (PR #69). This slice adds no model evals;
     if a later change pushes past the limit, raise it in the workflow, with the reason written down,
     before anything else.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Is Slack still the approval surface? | Yes, as [ADR-0007](../adr/0007-chat-surfaces.md): reach, reminders and a named approver. The alternative, an Approve button in the web chat, was explained and not chosen | 2026-12-17 |
| 2 | Who may approve? | An allow-list of Slack user IDs in `.env`. **Four-eyes is on by default**: the person who filed a proposal cannot approve it. One setting turns it off for the solo sandbox, and every decision made that way says so | 2026-12-17 |
| 3 | What does the chat do after filing? | Pause with `interrupt()` and resume in the same thread when the outcome is recorded. Not "file and forget" | 2026-12-17 |
| 4 | How many programs, holding which keys? | Two small ones plus the executor: a new **approver** (Slack tokens, approver DB role) and a **resumer** inside the existing gateway (reads `outcome` only). Not one process, and not Slack inside the gateway | 2026-12-17 |
| 5 | What runs the executor after an approval? | `make executor-watch`, live only, every ~15 s, started by hand with a go. Not the approver calling it, and not a manual rerun | 2026-12-17 |

Questions 6 and later are the AI's defaults, made with the design on 2026-12-17 and approved when this
spec is:

| # | Question | Proposal |
|---|---|---|
| 6 | How are the reminder, the louder message and the expiry timed? | 15, 30 and 240 minutes from filing (Kaval ADR-0048). After downtime, only the latest due step is sent. Settings `APPROVAL_REMINDER_MINUTES`, `APPROVAL_ESCALATE_MINUTES` (the expiry is SPEC-007's `PROPOSAL_EXPIRY_MINUTES`) |
| 7 | Where does the louder message go? | The same channel, with `@here`. There is one channel |
| 8 | What happens to `make decide`? | It stays as the fallback when Slack or the approver is down, under the same four-eyes rule |
| 9 | How do Slack IDs meet the filer's identity? | The allow-list is `SLACK_APPROVERS=U123=login,U456=other`: each Slack ID maps to the same string the proposal's `filed_by` holds (the signed-in account for the web chat, the OS login for the terminal). Four-eyes compares those |
| 10 | Where may four-eyes be turned off? | Only when `THALAM_ENV` is `local` (the default). In any other environment the switch is ignored. A decision made with it off carries the fixed reason `four-eyes off`, so the record shows it |
| 11 | How does the approver remember what it has sent? | A new append-only table `approval_notice` (the fourteenth), one row per card, reminder, louder message, expiry notice and final edit, with the Slack channel and message time. Restarting never resends. Widening K1 and K2 is an ACR (ACR-009), approved with this spec |
| 12 | Why can the resumer read `outcome` but nothing else new? | It must know a proposal's result and its thread. The agent role gains `SELECT` on `outcome` only, and still cannot see `decision`, who decided or why |
| 13 | Can the web chat file proposals? | Yes, in this slice: SPEC-007's amendment 9 left it for here. The gateway builds the chat with the proposal store and `filed_by` is the signed-in person. The no-write-names test for the gateway stays |

## Requirements

Each one is testable. IDs are never reused.

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-008-R1 | Migration `0006` adds `approval_notice`, append-only: the proposal, the kind (`card`, `reminder`, `escalation`, `expired`, `final`), the Slack channel and message time, and when. At most one row of each kind per proposal (a unique index), so a restart cannot send a second card, reminder or louder message | `services/shared/tests/test_approval_notice.py` |
| SPEC-008-R2 | Grants stay exact, as K2: `thalam_approver` gains `SELECT, INSERT` on `approval_notice` and `SELECT` on `execution`; the agent role gains `SELECT` on `outcome` only and still cannot read `decision`, `execution` or `approval_notice`; no role may `UPDATE` or `DELETE` `approval_notice` | `services/shared/tests/test_exact_grants.py` |
| SPEC-008-R3 | **Who may approve.** `SLACK_APPROVERS` maps Slack user IDs to the person's identity string. A click, or a `make decide`, by anyone not on the list for Slack is refused, writes no decision, and leaves an `audit_event`. An empty or malformed list refuses every click and says so at start | `services/approver/tests/test_clicks.py`, `services/approver/tests/test_listener.py`, `services/shared/tests/test_approval_settings.py` |
| SPEC-008-R4 | **Four-eyes.** Unless `APPROVAL_FOUR_EYES` is `off`, a decision by the person named in the proposal's `filed_by` is refused, from Slack and from `make decide`. `off` is honoured only when `THALAM_ENV` is `local`; elsewhere the setting is ignored and the program says so at start. A decision made with it off has the fixed reason `four-eyes off` | `services/shared/tests/test_four_eyes.py`, `scripts/dev/test_decide_four_eyes.py` |
| SPEC-008-R5 | **The card.** Each open `ask` proposal gets one card within 15 s in the one configured channel, built only from fixed words and the validated component, version, policy class and age, with who filed it; its buttons carry only the proposal id. A proposal already carded (R1) or `refused` gets none | `services/approver/tests/test_card.py` |
| SPEC-008-R6 | **A click becomes a decision.** A click by an allowed approver on an open proposal writes the decision through the same code path as `make decide`, as `thalam_approver`, with the mapped identity as who and a fixed reason (`approved in Slack` or `denied in Slack`); the card is edited to show it. A second click, a late click, a click on an expired, refused or decided proposal, and a replayed message are answered "ignored" with nothing written. Expiry is enforced where the decision is written, so it holds with the approver down | `services/approver/tests/test_clicks.py`, `services/shared/tests/test_four_eyes.py`, `services/shared/tests/test_decide.py` |
| SPEC-008-R7 | **Reminders and expiry.** From the filing time, once each and each recorded in `approval_notice`: a reminder in the card's thread at 15 min, a louder `@here` message at 30 min, an "expired, nothing was done" message at 240 min with the buttons removed. Settings that break `0 < reminder < escalate < expire` are all ignored for the defaults. After downtime only the latest due step is sent. A decided proposal gets none of them | `services/approver/tests/test_notices.py` |
| SPEC-008-R8 | **Outbound only, and the keys stay where they belong.** The approver reaches Slack only through Socket Mode and the Web API; it opens no listening port. `SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN` are named only in the approver's code, which names no Jira or ServiceNow write setting, no model and no executor import; a test fails if the agent, gateway or executor name a Slack token. If Slack or the approver is down, proposals stay open, `make decide` still works, and nothing is lost | `services/approver/tests/test_keys_and_ports.py` |
| SPEC-008-R9 | **The chat pauses and resumes.** After the agent files a proposal, the answer says it is filed and waiting, and the thread pauses with `interrupt()` on the Postgres checkpointer; the paused thread can call no tool. When the outcome is recorded, the resumer in the gateway resumes that thread once within 15 s with the outcome as a fixed word; the chat then says approved and done, denied, expired, refused, partial or failed, in fixed words naming the release. A second resume, or an outcome for a thread that is not paused, does nothing | `services/agent/tests/test_interrupt.py`, `services/gateway/tests/test_resumer.py` |
| SPEC-008-R10 | **`make executor-watch`** runs the SPEC-007 executor in `live` mode every ~15 s until stopped, refuses to start in `dry-run` (dry-run stays one pass, so it writes no `would_do` row every few seconds), is on the `ask` list in `.claude/settings.json`, and stops cleanly. Every SPEC-007 gate (policy again, decision, expiry, idempotency) applies on every pass | `services/executor/tests/test_watch.py`, `scripts/dev/test_makefile_targets.py` |
| SPEC-008-R11 | **The web chat can file.** The gateway builds the chat with the proposal store; `propose_release` there files a proposal with `filed_by` the signed-in person and pauses as R9. The gateway still names no write setting, no Slack token and no executor code | `services/gateway/tests/test_propose_web.py`, `services/agent/tests/test_agent_has_no_write_names.py` |
| SPEC-008-R12 | **Untrusted text is data.** Nothing from Slack except the user ID and the proposal id enters a decision, a notice or a message; a hostile payload (an unknown action, a non-numeric or foreign proposal id, an oversized body, extra fields, text claiming to be an approval) is ignored. A chat message saying "I approve proposal N" creates no decision, and a planted instruction in a card's source data cannot reach one | `services/approver/tests/test_clicks.py`, `services/approver/tests/test_card.py`, `services/approver/tests/test_listener.py`, `services/agent/tests/test_chat_cannot_approve.py`, `services/agent/tests/test_chat_cannot_approve.py` |
| SPEC-008-R13 | **The final state.** When the outcome is recorded, the approver edits the card to say what happened (done, denied, expired, refused, partial, failed) and records a `final` notice; if the card cannot be edited it posts one message in the card's thread instead | `services/approver/tests/test_final.py` |
| SPEC-008-R14 | The existing eval gates still pass with the pause in the graph: golden 29 and injection 14 at the same bars, no new model eval and no change to the 30-minute job limit unless risk 3 above forces it. The input screen and every SPEC-005 guard apply to a proposal filed from the web as before | `evals/chat/test_chat_evals.py`, `evals/screen/test_screen_evals.py` |
| SPEC-008-R15 | New settings (`SLACK_APPROVERS`, `SLACK_CHANNEL_ID`, `APPROVAL_FOUR_EYES`, `APPROVAL_REMINDER_MINUTES`, `APPROVAL_ESCALATE_MINUTES`, `THALAM_ENV`, `EXECUTOR_WATCH_SECONDS`) are in K3 with placeholders only in `.env.example`; K1 lists `approval_notice`, K2 the new grants, K9 the new make targets (`make approver`, `make executor-watch`); the architecture documents and the baseline lock move to ARCH-2.6 through ACR-009. No Slack ID, channel ID, token or workspace name is in git | `services/shared/tests/test_settings_listed.py`, `scripts/dev/test_makefile_targets.py` |
| SPEC-008-R16 | Live, in the real Slack workspace and the sandboxes: a proposal filed from the web chat; a card within 15 s; `make sandboxes` passing with the new Slack scope; a click on Approve and the Jira version and the ServiceNow change appear (executor watch running) and the chat thread resumes; a Deny that changes nothing; a click from a user not on the allow-list refused; the person who filed refused with four-eyes on and allowed with it off (the reason says so); a late click on an expired card ignored (one-minute expiry); a reminder and the louder message seen (short timings); the approver stopped and restarted without repeating a message; `make decide` still working with the approver down; the audit and notice rows read back with no raw outside text; `make azure-sweep` clean | live: `docs/labs/07-slack-approval-and-resume.md` |

## Failure and safety

This slice touches CLAUDE.md rule 3 (the agent never gets write access) and rule 4 (untrusted text), and
adds one new outside party, Slack.

- **How the agent stays read-only.** It gains `SELECT` on `outcome` and nothing else (R2). Slack tokens
  live only in the approver (R8); the approval key lives only with the approver; the write accounts live
  only with the executor. A model that is fooled, or a chat message that says "approve", cannot decide:
  the agent cannot write a decision and a test proves the chat cannot create one (R12).
- **What a click can and cannot do.** A button carries a proposal number. Everything else is looked up:
  who clicked (allow-list), who filed (four-eyes), whether it is still open and unexpired (decided where
  the decision is written, R6). A forged, stale or repeated click writes nothing.
- **Down or wrong.** Approver down: proposals stay open, `make decide` still works, and a restart sends
  nothing twice (R1, R7, R8). Slack down: same. Executor watch not running: an approval waits and then
  expires at four hours, as in SPEC-007. Resumer down: the chat thread stays paused until it is up, and
  the outcome is still in `make proposals`; nothing is lost. A paused thread that never gets an outcome
  is a proposal that expired, and expiry produces an outcome (R9).
- **Turning it off.** Stop `make approver` (no new cards; terminal decisions still work); blank the Slack
  tokens; stop `make executor-watch`; set `EXECUTOR_MODE` back to `dry-run`. Each stops one thing and none
  can approve anything.
- **Four-eyes cannot be switched off by accident.** The switch works only when `THALAM_ENV` is `local`,
  and every decision made with it off says so in its own reason text (R4).
- **Observed.** Every card, reminder, escalation, expiry notice and final edit is an `approval_notice`
  row; every click that is refused or ignored leaves an `audit_event`; `make proposals` shows what waits.
- **Secrets.** The Slack tokens and the allow-list live in `.env` only; none is printed, logged or put in
  a card; the repo holds placeholders (R15).

## Done when

The Phase 3 exit gate in [ROADMAP.md](../../ROADMAP.md): **a person approves in Slack; a Jira version and
a ServiceNow change appear in the sandboxes; a denied proposal changes nothing.** Plus the live proof of
R16 and Lab 07, an ADR for the approval surface and the pause-and-resume shape, the contracts at ARCH-2.6,
the dashboard refreshed and Phase 3 closed in the ROADMAP.

## Needed from Roshan

1. Approve this spec, including the defaults in questions 6 to 13 and the contracts change (ACR-009).
2. In the Slack app: add the `chat:write` scope, turn on Socket Mode and interactivity, create an
   app-level token, and reinstall. I can drive the browser steps if you sign in to Slack first; I never
   type a password.
3. Your own Slack user ID for the allow-list (a short `U...` string, not secret).
4. A **new Jira write token** for the executor's bot: the current one expires on **2026-12-21**.
5. A go before the first live write of each session (`make executor-watch` is on the `ask` list), and a
   go before each push and merge.

## Amendments made while building (2026-12-17)

What the build taught us, so the spec matches the code (CLAUDE.md, "keep the active spec current"):

1. **R3's allow-list governs Slack clicks.** `make decide` has no Slack ID; it is governed by four-eyes
   (R4) and by holding the approver database password.
2. **One person, several identities.** `SLACK_APPROVERS` maps a Slack user ID to the identity string
   `proposal.filed_by` holds: the OS login for the terminal, the Entra object id for the web chat.
   Joined with `+` (`U123=login+object-id`), they count as one person for four-eyes, so the web filer
   cannot approve their own proposal from Slack. The first name is who the decision is recorded as.
3. **The chat pauses only when this call filed a new, non-refused proposal.** A proposal already on
   file, or refused, answers as before and does not pause.
4. **A paused thread refuses new questions** (found in the spike's follow-up: a new question on a
   paused LangGraph thread silently ends the pause, so the outcome would never reach the chat). It says
   which proposal it waits for and offers another thread. This is what makes "the paused thread can call
   no tool" (R9) true.
5. **A decision with four-eyes off by the filer** carries the stored reason `…; four-eyes off`.
6. **The resumed message reaches the page** through a status banner and one read-only route,
   `GET /api/thread/{thread}/notice`, keyed by the signed-in account. The notice is cleared at the start
   of the next question.
7. **Refused clicks are audited.** `thalam_approver` gains `INSERT` (only) on `audit_event`, so a click
   by someone off the allow-list, or by the filer under four-eyes, leaves a row (K2, ACR-009).
8. **The spike passed.** On LangGraph 1.3.2 with the Postgres checkpointer, a separate process resumed a
   paused thread with `Command(resume=...)`, the interrupted node ran again from its top, and a second
   resume changed nothing. So the fallback in the design was not needed.

## Measured (filled in at the end)

Live (2026-12-17, Lab 07): approve, execute and card edit; deny; restart without repeats; short timings.
Tests: 1,828 passed; evals: screen 3, chat 20 (28 min, close to the 30-minute CI limit).
Caught by building, not by the spec: a new question cancels a paused thread; the web filer could approve
their own proposal under another identity. Hours, pages reviewed and tokens: not recorded this session.
Not yet seen live: a click from someone off the allow-list, four-eyes refusing the filer, the web chat
resuming. Each is covered by tests.
