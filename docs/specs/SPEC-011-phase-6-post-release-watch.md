# SPEC-011 — Phase 6: the post-release watch

- **Status:** Built
- **Roadmap phase / Jira:** Phase 6 · THL-7
- **Approved by / date:** Roshan, 2026-12-18, as written, including the freeze exemption in question 8

> `CLAUDE.md` wins over anything written here. Drafted on 2026-12-18
> ([ADR-0010](../adr/0010-ai-dlc-spec-driven-workflow.md)). Questions 1 to 4 were asked and answered
> by Roshan; the rest are the AI's defaults, approved when this spec is.

## Intent

After a release goes out, someone watches dashboards for a while, decides it is fine (or not), and
then tidies the records, often days late. This slice makes the watch **code**: compare four health
signals with the same service's numbers before the deployment, give a verdict, and file a proposal to
close the records. A person approves; the executor writes.

```text
make deploy  payments-gw 3.2.1   (stands in for CD: records the deployment, fake service now runs 3.2.1)
make watch   payments-gw 3.2.1   (role thalam_watcher: reads Prometheus; baseline vs window; verdict)
  healthy   → proposal: release the Jira version + close the change "successful"
  degraded  → proposal: close the change "successful_issues" + a recorded rollback recommendation
  unknown   → report only, no proposal
  → Slack card, a person decides, the executor writes and moves the release's state
chat: "how did payments-gw 3.2.1 do after release?" → reads the stored watch run
```

## Out of scope

- **DORA metrics** (question 4): a later spec, built on the outcomes this slice records.
- **Rolling anything back.** Thalam recommends; a person does it (question 3).
- A background scheduler, webhooks or alert-driven triggers. `make watch` is run by hand.
- Real CD: `make deploy` is a stand-in, as the Phase 4 evidence was seeded.
- Azure Monitor, Kaval's incidents (future scope FS-1), and hosting the watcher (Phase 7).

## Numbers

- **Cost: ₹0.** Prometheus and the fake service run on the laptop. No model call in the verdict; no
  Azure resource; `guardrails.json` untouched.
- **Window:** 15 minutes by default (`WATCH_WINDOW_MINUTES`, range 2 to 1440). The baseline is the
  same length of time ending at the deployment.
- **Freshness:** a watch run older than 60 minutes cannot back a "successful" close.
- **Data:** component names, versions, numbers and fixed words. No free text enters a run or a record.
- **Laptop memory:** Prometheus starts only with the `watch` Compose profile, with a short retention.
- **Risks to settle in the first tasks:**
  1. **ServiceNow states.** A change is created in New; closing may need each state in turn and an
     approval the write account cannot give. Spike it. Fallback: the executor closes only a change a
     person has already moved to Implement or Review, and says so otherwise.
  2. **Jira.** Marking a version released needs "Administer projects" for the bot. The current write
     token expires **2026-12-21**.
  3. **Menu size.** One more chat lookup may shift the local model's picks; the golden set decides.

**Sandbox spike, 2026-12-18 (plan Task 1).** Jira: the write bot can mark a version released (200);
it cannot delete one (401). ServiceNow: the write user can create a change but not update it through
the Table API (403 on every state change). Through the Change Management API the request is accepted
and judged by the state model, which refuses any jump from New (400, `transition_available: false`).
Still unproven: whether that API lets the write user close a change already in Review.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Where do the health signals come from? | A local Prometheus scraping a small fake service with a switch that makes it unhealthy | 2026-12-18 |
| 2 | Who decides healthy or degraded? | Code, with fixed thresholds against the baseline. The model only words it | 2026-12-18 |
| 3 | What may happen after approval? | Records only: Jira version and ServiceNow change; rollback stays a recommendation | 2026-12-18 |
| 4 | DORA now or later? | A second spec | 2026-12-18 |
| 5 | What are the thresholds? | Degraded if any: error ratio above 5 %, or more than 2 points above baseline; p95 latency above 1.5 times baseline; traffic below half of baseline; saturation above 90 % | |
| 6 | What is `unknown`? | Prometheus unreachable, or fewer than 80 % of the expected samples in either period. Never counted as healthy | |
| 7 | Who files the proposal? | The watcher, at the end of the window, through the same proposal code and policy as the chat. Its role gains `INSERT` on `proposal` | |
| 8 | May records be closed during a freeze? | **Yes, proposed change to the policy.** A freeze stops releasing; closing the record of a release already out does not. Today's rule would refuse it. Only the close steps are exempt | |
| 9 | Who moves the release's state? | `make deploy` writes `deploying` then `verifying`; the executor writes `released` after an approved healthy close. A degraded close leaves it `verifying` | |
| 10 | New tables | `deployment`, `watch_run`, `watch_signal`, all append-only | |

## Requirements

Proof paths are filled in by the plan.

| ID | Requirement | Proved by |
|---|---|---|
| SPEC-011-R1 | A fake service exports request, error, latency and saturation metrics and can be switched to degraded; Prometheus is pinned by digest, listens on 127.0.0.1 and is off unless the `watch` profile is used | `scripts/dev/test_fake_service.py`, `scripts/dev/test_compose.py` |
| SPEC-011-R2 | `make deploy` records a deployment and moves the release from `change_approved` to `verifying`; any other starting state is refused | `services/watcher/tests/test_watch_run.py`, `services/collector/tests/test_load.py` |
| SPEC-011-R3 | The watcher builds its queries from fixed templates and the validated component name only | `services/watcher/tests/test_watch_signals.py` |
| SPEC-011-R4 | The verdict is a pure function of the two periods' numbers, with the thresholds in question 5 | `services/watcher/tests/test_watch_verdict.py` |
| SPEC-011-R5 | A failed or thin read gives `unknown`, which files nothing | `services/watcher/tests/test_watch_signals.py`, `services/watcher/tests/test_watch_verdict.py` |
| SPEC-011-R6 | Each run stores one row and one row per signal (baseline, observed, limit, result), append-only | `services/shared/tests/test_watch_schema.py`, `services/watcher/tests/test_watch_run.py` |
| SPEC-011-R7 | `healthy` files one close proposal and `degraded` files one close-with-issues proposal; watching again does not file a second for the same run | `services/watcher/tests/test_watch_run.py`, `services/approver/tests/test_close_card.py` |
| SPEC-011-R8 | Policy: a `successful` close is `never` unless it cites a healthy, fresh run; releasing a Jira version is `never` on anything but that | `policy/policy_test.rego`, `services/shared/tests/test_policy.py` |
| SPEC-011-R9 | Policy: a freeze does not refuse a close step; it still refuses creating records and a go | `policy/policy_test.rego`, `services/shared/tests/test_policy.py` |
| SPEC-011-R10 | The executor releases the Jira version and closes the ServiceNow change, each idempotent, with `successful` or `successful_issues` | `services/executor/tests/test_close_steps.py`, `services/executor/tests/test_close_run.py` |
| SPEC-011-R11 | After an approved healthy close the release is `released`; after a degraded one the rollback recommendation is on the record and the state is unchanged | `services/executor/tests/test_close_run.py` |
| SPEC-011-R12 | The watcher has its own database role with no write key for Jira or ServiceNow; the agent gains `SELECT` only | `services/shared/tests/test_watch_schema.py`, `services/shared/tests/test_exact_grants.py` |
| SPEC-011-R13 | The chat answers from the latest stored run, says how old it is, and never runs a watch | `services/agent/tests/test_watch_lookup.py` |
| SPEC-011-R14 | Golden and injection evals cover the new lookup and still pass (`make evals`) | `evals/chat/test_chat_evals.py` |
| SPEC-011-R15 | Live proof, both paths: a healthy release closed in the sandboxes, and a degraded one closed with issues | live: `docs/labs/10-post-release-watch.md` |

## Failure and safety

- **Prometheus down or the fake service gone:** `unknown`, printed with the reason. Nothing is filed.
- **A wrong verdict:** a person still decides on the Slack card, which shows the numbers; deny it.
- **One of two writes fails:** each step is idempotent, so the same approved proposal is safe to retry.
- **Off switch:** do not run `make watch`; without the Compose profile nothing new runs.
- **Non-negotiables:** the agent stays read-only; only the executor writes outside; metric label
  values are not read back into text; no URL or credential enters git.

## Done when

ROADMAP Phase 6's first two lines are ticked (DORA moves to a later spec, after Phase 7), and Lab 10 shows both
paths live: deploy, watch, verdict, Slack approval, records closed in Jira and ServiceNow.

## Amended at build (2026-12-18)

- **Order of the healthy steps:** `servicenow.close_change` first, then `jira.release_version`. The
  close is the step most likely to be refused, and then nothing at all has happened.
- **The ServiceNow close** goes through the Change Management API, from Implement (through Review) or
  from Review only; a person advances the change there first. Anything earlier is `rejected` and tried
  again. The Table API refuses the write user any update.
- **More refusal reasons:** `not_verifying` and `watch_not_degraded`.
- **`release_event.source`** (`files` or `runtime`) was needed so `make load` still passes after a
  deployment.
- **Filing:** the chat's proposal interface is unchanged; the watcher has its own `CloseSink`.
- **The executor needs `USAGE` on `release_event_id_seq`**, as that table uses a serial column.

## Measured (filled in at the end)

Live proof on 2026-12-18 ([Lab 10](../labs/10-post-release-watch.md)), local window 2 minutes:

| Case | Verdict | Result |
|---|---|---|
| `payments-gw` 3.3.0 | `healthy` | change closed `successful`, Jira version released |
| `pricing-svc` 1.8.0, made unhealthy | `degraded` (errors, latency, saturation) | change closed `successful_issues`, rollback recommended, version not released |
| Prometheus stopped | `unknown` | nothing filed, exit 4 |

- Closing a change that is in Implement works: the executor moves it to Review, then Closed. This was
  the unproven point after the sandbox test.
- Four-eyes refused both first approvals, because the same person filed them. The lab was run with
  `APPROVAL_FOUR_EYES=off` (local only).
- A person was meant to advance each change. Claude did it in the browser as `admin`, at Roshan's
  request, including the sandbox's own approvals.
- Cost: ₹0. Hours, pages reviewed and tokens were not recorded.
