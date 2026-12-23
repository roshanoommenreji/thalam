# SPEC-013 — Phase 7, slice 2: the whole loop on the VM

- **Status:** Built
- **Roadmap phase / Jira:** Phase 7 · THL-8
- **Approved by / date:** Roshan, 2026-12-19

> One page. `CLAUDE.md` wins over anything written here.

## Intent

Slice 1 put the chat on Azure. Slice 2 puts the rest there, so a release can be checked, proposed,
approved in Slack, acted on and watched without any Thalam process running on the laptop.

## Out of scope

- Flux, signed images, SBOM, promotion by digest, restore drill (slice 3).
- Scheduling the checker, noter or watcher: each still runs when asked.
- Watching Thalam's own metrics; the release calendar file; hosted model calls; Foundry IQ; prod.
- Keeping the database between sessions.

## Numbers

Same VM and hourly rate as SPEC-012, so no new Azure resource and no new cost. No model call is added
beyond the local one. Memory: 4.7 of 15.9 GB used in slice 1; what is left must hold the new pods.
Data: the fixture company, plus the sandboxes' records and Slack user IDs (never in git).

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | How does the executor run there? | Dry-run first; then, with a go, the sandbox write tokens for one live proof | 2026-12-19 |
| 2 | What happens to the records when the VM is deleted? | Copied to the laptop before deletion; a braked VM loses that session's | 2026-12-19 |
| 3 | What does Prometheus watch? | The fake service only | 2026-12-19 |
| 4 | Long-running or on demand? | Approver and executor run; checker, noter and watcher are one-off jobs (approved design) | 2026-12-19 |

## Design

The same chart gains: the approver and the executor (watch mode) as Deployments; Prometheus and the
fake service, reachable only inside the cluster; and the checker, noter, deploy stand-in and watcher
as Jobs started from the laptop over SSH. Each process keeps its own database role and its own Secret.
The write settings are a separate vault push, so an ordinary session has no write token anywhere.

## Requirements

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-013-R1 | An ADR amends ADR-0025 before any write token reaches the vault: which tokens, who reads them, for how long | ADR; test on the secret list; live: `docs/labs/12-the-whole-loop-on-the-vm.md` |
| SPEC-013-R2 | Each process gets only its own database password and tokens. No other pod, and never `agent` or the gateway, gets a write or Slack setting | chart test |
| SPEC-013-R3 | The executor's mode is `dry-run` unless a session asks for `live` in one explicit command; no default, no file in git, can make it live | chart test; live |
| SPEC-013-R4 | Write tokens are pushed only by their own command, never by `vault-push` or `staging-up`, and are removed from the vault after the proof | ops tests; live |
| SPEC-013-R5 | The approver posts a card for a proposal filed in the web chat, and only an allow-listed click decides it | live: `docs/labs/12-the-whole-loop-on-the-vm.md` |
| SPEC-013-R6 | In dry-run, an approved proposal records `would_do` steps and no outcome; a denied one records `denied` and the chat resumes (amended 2026-12-19: the chat resumes only on an outcome, which a dry run never records) | live: `docs/labs/12-the-whole-loop-on-the-vm.md` |
| SPEC-013-R7 | Live, one approved proposal creates one Jira version and one ServiceNow change, and repeating it on a rebuilt database creates no duplicate | test against the fakes; live |
| SPEC-013-R8 | The checker, noter and watcher each run from one laptop command and print their result | ops tests; live |
| SPEC-013-R9 | The watcher gives `healthy` and `degraded` from the in-cluster Prometheus; neither it nor the fake service has a port open outside (amended 2026-12-23: the watcher also accepts the one host name `prometheus`, the chart's Service, because the job is a pod and cannot reach loopback) | chart test; ops test that the job's address is one the watcher reads; live, both ways |
| SPEC-013-R10 | One command copies proposals, decisions, executions, outcomes and audit events to a path outside the repository | ops test; live |
| SPEC-013-R11 | Lab 12 records memory with every pod up and the time from a click to the executor's outcome | live: `docs/labs/12-the-whole-loop-on-the-vm.md` |

## Failure and safety

- **Two approvers:** the laptop's and the VM's would share one Slack app, and a click could reach
  either. Only one may run; Lab 12 says to check first.
- **VM deleted with proposals waiting:** they are gone, and their Slack cards no longer do anything.
- **Write token on a cloud VM:** the VM's identity can read the vault, so anyone with root on the VM
  can read what is in it. Pod-level separation is Kubernetes Secrets, not the vault. Hence R4, and
  SSH from one address (SPEC-012-R7).
- **Rule 3:** `agent` stays read-only; only the executor's pod writes. **Rule 4:** unchanged.
- **Unchecked, to settle in the plan:** whether today's executor really creates no duplicate on an
  empty database (R7), and whether the pinned Prometheus image has `linux/arm64`.

## Done when

From nothing: `staging-up`; check, propose, approve in Slack and see dry-run steps; deploy and watch
both ways; one live proof with a go; records copied; VM deleted; write tokens gone from the vault;
`make azure-sweep` clean. Phase 7's roadmap line stays open until slice 3.

## Measured (2026-12-23)

R5 to R11 are proved live, in [Lab 12](../labs/12-the-whole-loop-on-the-vm.md), over three sessions.
R7's second half was proved in the third: the saved database was restored onto a fresh VM (267 rows in
27 tables matched), a new proposal (4) for `ledger-svc 4.3.0` was approved in Slack, and the executor
reported `already_done` for both steps ("version exists", "change exists"). Afterwards Jira still
held one version (10037) and ServiceNow one change (CHG0030015). The executor decides this by asking
the sandboxes, not by its own tables, so the proof holds even on an empty database. `staging-dry` ran
at once, and the sweep was CLEAN 12 of 12 after `make staging-down`.

Did the spec catch anything the old way would have missed? The live run did, not the tests: the VM's
watch job set an address the watcher refused (fixed, ACR-018), and a dry-run approval leaves the web
chat paused, so a second release needs a second thread name. Two sessions, about 5 hours of VM time.
Memory with every pod up: 2.7 GiB of 15. Click to executor step about 7 s; click to outcome about 4 s.
