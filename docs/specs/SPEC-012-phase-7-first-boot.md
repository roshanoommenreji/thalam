# SPEC-012 — Phase 7, slice 1: first boot on Azure

- **Status:** Built
- **Roadmap phase / Jira:** Phase 7 · THL-8
- **Approved by / date:** Roshan, 2026-12-18

> One page. `CLAUDE.md` wins over anything written here.

## Intent

Start Thalam's web chat on one Arm VM in Azure from nothing, ask it a question, and delete it again,
without the bill being able to run away. This is the walking skeleton the next two slices build on.

## Out of scope

- Approver, executor, checker, noter, watcher and Prometheus on the VM (slice 2).
- Flux, signed images, SBOM, promotion by digest, restore drill (slice 3).
- A local k3d cluster (question 2), AKS (question 3), prod.
- Hosted model calls, ServiceNow read, Foundry IQ, Slack and any write credential on the VM.

## Numbers

Prices from the Azure retail price API, `eastus2`, 2026-12-18.

| Item | Price |
|---|---|
| VM `Standard_D4ps_v6` (Arm, 4 vCPU, 16 GB) | ₹13.01 an hour |
| 64 GB Standard SSD (E6) | ₹446 a month, about ₹0.61 an hour while it exists |
| Standard public IPv4 | ₹0.46 an hour while it exists |
| Key Vault operations | ₹2.79 per 10,000 |

About ₹14 an hour, ₹565 for 40 hours, ₹0 between sessions. A VM left up all month would cost about
₹10,300, far past the ₹1,500 ceiling, so R4 to R6 matter more than any feature here. Images go to
GitHub's registry (no Azure Container Registry, which is ₹15.48 a day).

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | What does the first spec cover? | A walking skeleton: containers and one boot on Azure (first answered "containers and k3d", changed by question 2) | 2026-12-18 |
| 2 | Laptop k3d first, or straight to Azure? | Straight to Azure: the laptop's memory is already over-used | 2026-12-18 |
| 3 | k3s on one VM, or AKS? | k3s on one VM (AKS's documented system pool is 2 × 4 vCPU, about ₹30 an hour) | 2026-12-18 |
| 4 | Between sessions | Delete everything | 2026-12-18 |
| 5 | Which VM, given the local model must run on it | 16 GB. `D4ps_v6`: the first pick, `B4ps_v2`, has a quota of 0 vCPUs on this subscription | 2026-12-18 |
| 6 | DORA | Moves after Phase 7 | 2026-12-18 |

## Design

Two Terraform roots, so deleting the VM can never delete a guardrail:

- `infra/envs/azure/` (exists, permanent): budgets, policy, brake, and now the Key Vault.
- `infra/envs/azure-staging/` (new, per session): network, NSG, public IP, disk, VM, its role on the
  vault. `cloud-init` installs a pinned k3s.

On the VM, a Helm chart runs Postgres, Ollama (`granite4:3b`) and the gateway with its input screen.
A job migrates, creates the roles and loads the fixture company. The gateway keeps listening on
`127.0.0.1` inside its pod; the way in is an SSH tunnel plus `kubectl port-forward`, so sign-in still
sees `http://localhost:8000`.

## Requirements

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-012-R1 | An ADR amends ADR-0014 before any VM exists: policy allows one VM, `Standard_D4ps_v6`, by one name; every other VM, scale sets and AKS stay denied. Numbers live in `guardrails.json` | policy tests; `scripts/dev/test_budget_wiring.py`; live: a wrong size is refused |
| SPEC-012-R2 | Images for the gateway and jobs are `linux/arm64`, built on GitHub's Arm runners, pushed to GitHub's registry, and hold no secret | CI job; gitleaks on the build context |
| SPEC-012-R3 | `make staging-up` creates the whole environment from nothing and can be run again safely; `make staging-down` deletes all of it | live, twice |
| SPEC-012-R4 | The brake runbook also deletes the VM, disk and IP: nightly at 02:00 IST and at the budget lines. Its identity gets no more than that needs | runbook tests; live: a VM left up is gone next morning |
| SPEC-012-R5 | The VM shuts itself down (deallocates) after a set time even if the runbook fails | Terraform test; live |
| SPEC-012-R6 | `make azure-sweep` fails if a VM, disk or IP is left behind | sweep tests; live |
| SPEC-012-R7 | The only inbound rule is SSH, by key, from one address taken from `.env`, never from git | Terraform test; live: port scan |
| SPEC-012-R8 | Secrets are in Key Vault and read by the VM's own identity. `.env` is never copied to the VM. Only the gateway's and the database's secrets are there: no write token | test on the secret list; live |
| SPEC-012-R9 | A pod that does not need a secret cannot read it (`agent` stays read-only, CLAUDE.md rule 3) | chart test |
| SPEC-012-R10 | No hosted model call: `LLM_HOSTED_ROUTES` is empty and no Foundry key is on the VM | chart test |
| SPEC-012-R11 | A signed-in question about the fixture company gets a correct answer, and the input screen is loaded | live: `docs/labs/11-first-boot-on-azure.md` |
| SPEC-012-R12 | Lab 11 records time to boot, time per answer and memory used, so the VM size is checked by measurement | live: `docs/labs/11-first-boot-on-azure.md` |

## Failure and safety

- **Forgotten VM:** three layers: your `staging-down`, the VM's own shutdown (R5), the 02:00 brake (R4).
  R5 alone stops the compute charge but leaves disk and IP billing until deleted.
- **Claude Code cannot run `terraform destroy`** (`.claude/settings.json`), so `staging-down` is
  Roshan's command. No other route for Claude Code is added.
- **Not enough vCPU quota** (not yet read; `Microsoft.Compute` may need registering): found before the
  build, not during it.
- **Your address changes:** SSH stops working; run `staging-up` again.
- **Image too big or models missing:** the screen is closed, so every question is refused, not
  answered unscreened.
- Release data on the VM is the fixture company only. Untrusted text handling is unchanged.

## Done when

From nothing: `staging-up`, sign in through the tunnel, one correct answer, `staging-down`,
`make azure-sweep` clean. Lab 11 has the measurements and the negative cases (wrong VM size refused,
forgotten VM deleted overnight). Phase 7's roadmap line stays open until slice 3.

## Measured (filled in at the end)

Hours · pages reviewed · defects after merge · tokens used · did the spec catch anything the old way
would have missed?

All live proofs are done (2026-12-20). First boot worked first time; 2 defects found live
(`staging-down` placeholder key; a dead tunnel holding the port). R4, R5 and R6 proved live on
2026-12-19 and 20 (Lab 11); R3's second teardown ran on 2026-12-20 and the sweep was clean. Since
then the same teardown has deleted two more VMs (a staging and a prod session). Hours, pages and
tokens were not counted.
