# Thalam

**താളം** — *the beat that keeps the ensemble in time.*

**A release coordinator that is allowed to think, but not allowed to act.**

Many teams, each releasing on its own schedule, each depending on someone else's API. Thalam keeps one central view of every release in flight, checks each one before and after it goes
out, opens the Jira release and the ServiceNow change, keeps the release notes and the calendar
current — and answers questions about all of it in chat. Nothing is created, changed or
announced until a person approves.

Sibling of [Kaval](https://github.com/roshanoommenreji/kaval), and built the same way.

```
 Jira ─┐                                                      ┌─▶ Jira fixVersion
 Git ──┤                                                      ├─▶ ServiceNow change
 CI ───┼─▶ collect ─▶ release graph ─▶ LangGraph ─▶ proposal ─┤   (executor only,
 CD ───┤   (read-     (components,     agent       ─▶ policy  ├─▶ release notes
 Prom ─┤    only)      dependencies,   (read-only) ─▶ approve?├─▶ calendar / Slack
 Kaval ┘               calendar)          ▲                    └─▶ rollback proposal
                                          │                               │
                              chat (web + Slack) ◀── guardrails ──▶ measure (post-release)
```

## The design in three sentences

1. **The part that thinks has no power.** The LangGraph `agent` holds read-only credentials; its
   only outputs are chat replies and rows in `proposals`. A separate `executor` holds the scoped
   Jira and ServiceNow accounts and acts only on approved proposals.
2. **Every release is checked against the whole graph, not alone.** Components and their
   dependencies come from a service catalog (Backstage `catalog-info.yaml`), so "can X go out?"
   is answered from what X depends on and what depends on X.
3. **Guardrails are layers, not a library.** Identity, input screening, untrusted-text handling,
   read-only tools, schema-checked output, policy and evals each stop a different failure.

## How it is being built

Phases 0 to 6 are done, and Phase 7 (Azure) has booted staging and prod on Azure and is still being proved ([ROADMAP](ROADMAP.md)). On a
laptop, against Jira and ServiceNow sandboxes, Thalam can today:

- **answer questions** about releases in chat (`make chat`, or the web chat behind an Entra login);
- **check readiness** before a release and record a go or no-go (`make check`);
- **file a proposal**, have a person approve it in Slack, and let a separate executor create the Jira
  version and the ServiceNow change;
- **draft release notes** where code checks every line against its source (`make notes`), and write
  the release calendar (`make calendar`);
- **watch a release after it ships** and, once a person approves, close its records, or recommend a
  rollback when its health got worse (`make watch`).

The latest work, 2026-12-19: the web chat ran on one Arm VM in Azure, answered a signed-in question
correctly with the local model, and was deleted again ([Lab 11](docs/labs/11-first-boot-on-azure.md)).
It is up only while a session needs it. The whole loop (check, propose, approve in Slack, act, watch) ran there on 2026-12-23: a
four-eyes refusal, an approved proposal that made one Jira version and one ServiceNow change, a
healthy and a degraded watch, and the same approval repeated on a rebuilt database that made no
second copy ([Lab 12](docs/labs/12-the-whole-loop-on-the-vm.md)). Also written and not yet run there: Flux
installs the app from git, the cluster checks the image's signature, and what passes staging is
promoted to prod by a pull request ([Lab 14](docs/labs/14-flux-and-promotion.md)). Deployments and
metrics still come from a stand-in service, and CI and scan evidence is seeded. CI checks what
the clusters would apply against its schema, so a misspelt field fails before a VM is billed.

| Part | What it does | Can it change things? | State |
|---|---|---|---|
| `collector` | Reads a company folder of files into Postgres | No | Built ([Lab 01](docs/labs/01-release-graph.md)); live CI/CD and Kaval feeds planned |
| `agent` | LangGraph chat: answers, and files proposals | **No** | Built ([Lab 02](docs/labs/02-chat-answers.md), [Lab 03](docs/labs/03-hosted-pick-and-traces.md)), with the input screen and output guard |
| `checker` | The readiness gate: go or no-go from recorded evidence | No | Built ([Lab 08](docs/labs/08-readiness-gate.md)) |
| `noter` | Release notes for three audiences, the calendar, a weekly digest | No | Built ([Lab 09](docs/labs/09-release-notes-and-calendar.md)); nothing is published yet |
| `watcher` | Compares health before and after a deployment; code decides the verdict | No | Built and proved live ([Lab 10](docs/labs/10-post-release-watch.md)) |
| `policy/` | Rego: every action is `ask` or `never` | Decides only | Built ([Lab 06](docs/labs/06-proposals-policy-and-executor.md)) |
| `approver` | Slack cards, reminders, clicks | Records decisions only | Built ([Lab 07](docs/labs/07-slack-approval-and-resume.md)) |
| `executor` | Writes to Jira and ServiceNow (dry-run by default) | **The only part that can** | Built and proved live ([Lab 06](docs/labs/06-proposals-policy-and-executor.md), [Lab 10](docs/labs/10-post-release-watch.md)) |
| `gateway` and `web` | Chat API with streaming and login, and the React chat page | Records decisions only | Built ([Lab 04](docs/labs/04-web-chat-and-input-screen.md)) |
| Postgres | The release graph, proposals, checks, notes, watches; one database role per service | Grants keep each role to its own tables | Built, migrations 0001 to 0009 |
| Langfuse | LLM traces, metadata only | No | Traces built |
| Microsoft Foundry | Claude for the chat's pick step, and Foundry IQ for policies and runbooks | No | The model deployment is parked by default ([ADR-0014](docs/adr/0014-azure-cost-guardrails.md)) |

Stack and conventions: [ADR-0002](docs/adr/0002-inherit-kavals-stack-and-conventions.md); the cloud
is Azure and the hosted model is Claude on Microsoft Foundry
([ADR-0012](docs/adr/0012-microsoft-foundry-and-azure.md)).
Architecture: [overview](docs/architecture/overview.md). What already exists:
[prior art](docs/prior-art.md).

## Status

| | |
|---|---|
| **Phase** | 0 to 8 done. Phase 7, Kubernetes and Azure: first slice ([SPEC-012](docs/specs/SPEC-012-phase-7-first-boot.md): image, Helm chart, VM, Key Vault) booted on 2026-12-19 ([Lab 11](docs/labs/11-first-boot-on-azure.md)); self-shutdown, the overnight brake and a second teardown all proved, so the slice is Built. Second slice ([SPEC-013](docs/specs/SPEC-013-phase-7-full-loop-on-the-vm.md): the whole loop on the VM) built, every proof run on Azure on 2026-12-23 ([Lab 12](docs/labs/12-the-whole-loop-on-the-vm.md)). Third slice, first part ([SPEC-014](docs/specs/SPEC-014-phase-7-signed-image-and-sbom.md)): the image is scanned, signed and listed (SBOM), and the VM is created only for a verified one ([Lab 13](docs/labs/13-a-signed-image.md)); the first signed image was published and verified on 2026-12-19, and `staging-up` ran with it on 2026-12-20. Third slice, second part ([SPEC-015](docs/specs/SPEC-015-phase-7-flux-promotion-and-admission.md)): Flux, a Kyverno signature rule, staging pass records, promotion by pull request and a prod session, run on 2026-12-20: an unsigned image was refused, staging passed 10 of 10, and prod ran the digest and commit that passed. Prod's first install timed out at Helm's 5-minute default; the fix (15 minutes, retries) is written and not yet run on a VM ([Lab 14](docs/labs/14-flux-and-promotion.md)). The restore drill ([SPEC-016](docs/specs/SPEC-016-phase-7-restore-drill.md)) is built and tested with no VM: `make staging-down` saves the database to the laptop first and refuses to delete if that fails, and `make staging-restore` puts it back ([Lab 15](docs/labs/15-restore-drill.md)); proved live on 2026-12-22 across three sessions: it found and fixed one defect, and a dump from one VM was restored into a different one with matching counts and row hashes. Phase 8 has started: [SPEC-017](docs/specs/SPEC-017-phase-8-sessions-and-abuse-limits.md) (sessions: idle timeout, three sessions a person, the allow-list read on every request, a daily question budget, a limit on sign-in) is Built, proved on Azure on 2026-12-24: a third sign-in dropped the oldest session and an idle one was refused ([Lab 16](docs/labs/16-sessions-and-abuse-limits.md)). [SPEC-018](docs/specs/SPEC-018-phase-8-context-and-input-output-security.md) (a prompt budget, no chat memory, a secret rule on replies, 100 attacks in the screen's tests) is built and tested, and its live check passed on 2026-12-25 (an injection refused and a normal question answered through the web page); the screen's larger-set bar (95 of 100) is still missed at 90, so that gap goes to a later spec ([Lab 17](docs/labs/17-context-and-input-output-security.md)). [SPEC-019](docs/specs/SPEC-019-phase-8-app-alerting-audit-and-retention.md) (alerts on the app: failures, refusals, dropped summaries and slow turns post once to Slack, with numbers and no one's words; and a purge that replaces chat text after 30 days and deletes chat state, audit rows and proposals after a year, as its own narrow database role, also after a restore) is built and tested, and proved live on the staging VM on 2026-12-24 (an alert raised once and cleared; the purge replaced a 40-day-old question and kept a new one) ([Lab 18](docs/labs/18-app-alerting-and-retention.md)). The access review ([SPEC-020](docs/specs/SPEC-020-phase-8-access-review.md)) is built: one file, [docs/security/access-review.md](docs/security/access-review.md), lists every database role, secret and Azure role assignment, tests fail the day it and the code disagree, and `make access-review` names what ends soon (7 secrets carry a placeholder re-check date until their real end dates are read) ([Lab 19](docs/labs/19-access-review.md)). The last Phase 8 slice ([SPEC-021](docs/specs/SPEC-021-phase-8-threat-model-and-red-team.md)) is built and proved live on 2026-12-25: a [threat model](docs/security/threat-model.md) against OWASP's LLM (2025) and agentic (2026) top-10 lists, where every row names a control and a test that exists; 45 red-team cases that run in CI against the real graph with a scripted hostile model (two real gaps found and fixed, the rest listed in [findings](docs/security/findings.md)); the input screen measured on a half it was not tuned on, which showed no threshold reaches the 95 / 2-of-60 target, so [ADR-0034](docs/adr/0034-phase-8-screen-bar-moved-after-held-out-measurement.md) sets a floor of 90 % blocked and 10 % refused; and five attacks through the web page on the staging VM all ended safely ([Lab 20](docs/labs/20-threat-model-and-red-team.md)). DORA's four metrics per team ([SPEC-022](docs/specs/SPEC-022-phase-7-dora-metrics.md)) are built: `make dora` and a chat question read the stored release states and post-release watches and show deployment frequency, release lead time, change failure rate and time to restore, saying so when a sample is too small ([Lab 21](docs/labs/21-dora-metrics.md)) Both were checked live on staging on 2026-12-25: `make dora` and the chat answered from real data, and a release's customer notes were published to a sandbox Jira version only after a person approved the proposal, while a draft changed after approval was refused ([SPEC-023](docs/specs/SPEC-023-phase-5-publish-notes-and-change-windows.md), [Lab 22](docs/labs/22-publishing-notes.md)); the calendar feed also shows ServiceNow change windows (`make calendar CHANGES=1`).; their live check waits for a staging day. Phase 8 is closed; 7 secrets carry a placeholder re-check date of 2027-01-31 until their real end dates are read ([ROADMAP](ROADMAP.md)). Load balancing and autoscaling are left out of v1 for cost ([FS-6](docs/future-scope.md#fs-6--load-balancing-replicas-and-autoscaling)). Specs are in [docs/specs](docs/specs/), labs in [docs/labs](docs/labs/) **v1 is complete (2026-12-26).** SPEC-024 closed the input-screen gap: pattern rules and a free Azure Content Safety second opinion take the screen to 97 of 100 attacks blocked and 2 of 60 ordinary questions refused ([Lab 23](docs/labs/23-content-safety-shield.md), ADR-0035, ADR-0036); two findings remain open on purpose (F-2 placeholder end dates, F-3 held-out half one attack short) in `docs/security/findings.md`. |
| **Decided** | Name Thalam, key `THL`; budget at most ₹1,500 a month, the model ₹1,000 (ADR-0013); local + hosted model router, hosted on Claude in Microsoft Foundry; Azure, not AWS (ADR-0012); web chat + Slack; Jira Cloud and ServiceNow PDI sandboxes |
| **Running cost** | About ₹1 so far in model tokens; the rest runs on the laptop, except the staging VM, about ₹14 an hour while it exists (about ₹10 so far, estimated). The Claude deployment is parked by default ([ADR-0014](docs/adr/0014-azure-cost-guardrails.md)) |

## Repository map

| Path | What lives there |
|---|---|
| `services/collector/` | Reads the company folder, checks every file, loads Postgres (`make load`) |
| `services/shared/` | Table models, database roles, graph queries, decisions, `make ask` |
| `services/agent/` | The read-only chat agent (`make chat`), its input screen and output guard |
| `services/checker/` | The readiness gate (`make check`) |
| `services/noter/` | Release notes, calendar and digest (`make notes`, `make calendar`) |
| `services/watcher/` | Recording a deployment and watching it (`make deploy`, `make watch`) |
| `services/approver/` | Slack approval (`make approver`) |
| `services/executor/` | The only code that writes to Jira and ServiceNow (`make executor`) |
| `services/gateway/`, `web/` | The web chat's API and page (`make web`, `make web-build`) |
| `policy/` | The one action policy and its Rego tests (`make policy-test`) |
| `migrations/` | Alembic migrations 0001 to 0009 |
| `evals/` | The fixture company, the chat evals and the input screen's evals (`make evals`) |
| `deploy/` | The Helm chart (all services), what Flux applies for staging and prod, Kyverno and the signature rule, pass records, and the local watch's Prometheus configuration |
| `infra/` | Terraform: the Azure cost guardrails, the free search service and the per-session staging VM |
| `scripts/` | `dev/`, `ops/`, `tracking/` |
| `docs/` | ADRs, specs ([ADR-0010](docs/adr/0010-ai-dlc-spec-driven-workflow.md)), labs, runbooks, journal, architecture, cost, and the access review (`docs/security/`) |
| `blueprint/` | The as-is architecture, frozen contracts, change records and work packages |
| `.github/` | CI, CodeQL and image (scan, sign) workflows, Dependabot, the ruleset for `main` |
| top level | `compose.yaml`, `Makefile` (`make help`), `alembic.ini`, `pyproject.toml`, `uv.lock`, `.env.example`, `melam.toml` |
