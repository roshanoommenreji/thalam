# SPEC-012 plan — first boot on Azure

> **For agentic workers:** use `superpowers:executing-plans`. Each task is test first, then code, then
> a local commit. No push without Roshan's go.

**Goal:** from nothing, one Arm VM answers one signed-in chat question, then is deleted.
**Architecture:** guardrails and Key Vault stay permanent; `infra/envs/azure-staging/` holds the
session's VM; k3s runs Postgres, Ollama and the gateway from one Helm chart.
**Spec:** [SPEC-012](../SPEC-012-phase-7-first-boot.md) · [ADR-0025](../../adr/0025-phase-7-one-vm-and-its-brake.md)

**Constraints:** every number in `guardrails.json` once; no resource name, address or ID in git; the
agent holds no write credential; images `linux/arm64`, pinned by digest; Claude Code does not run
`terraform destroy` or `make staging-down` while `.claude/settings.json` denies it (ADR-0025
decision 6).

**Gates (Roshan's go):** registering resource providers (T1); `guardrails-apply` (T7); copying
secrets to Key Vault (T7); `staging-up` (T8); any push or merge.

## Tasks

### T1 — Can Azure do this? (R1, read-only until the go)
- [ ] `az provider show` for `Microsoft.Compute`, `Microsoft.Network`, `Microsoft.KeyVault`. Compute
      is `NotRegistered` today. **Go**, then `az provider register` for each.
- [x] Quota and size, 2026-12-18: `Bpsv2` is 0, so the size is `Standard_D4ps_v6` (`Dpsv6` 10 of 10
      free, total 10). Restricted in zone 3 only, so the VM sets no zone 3.
- [ ] `az provider show -n Microsoft.Compute --expand resourceTypes/aliases`: record the aliases for
      VM size, OS disk size and data disks. The policy rule uses only aliases seen here.
- If quota or the size is refused, stop and tell Roshan.

### T2 — Numbers and policy (R1)
Files: `guardrails.json`, `policy/vm.json` (new), `policy.tf`, `tests/test_azure_policy.py`,
`scripts/dev/test_budget_wiring.py`, `docs/cost/README.md`.
- [ ] Add `hosting`: `vm_name` `thalam-staging`, `vm_size`, `os_disk_gb` 64, `max_hours` 6,
      `inr_per_hour` 14. Take VMs off `not_allowed_types`; scale sets and AKS stay.
- [ ] Failing tests: wrong name, wrong size, 128 GB disk, a data disk, `centralindia`, and a size sent
      as text are refused; the approved VM passes (the ADR-0014 capacity lesson).
- [ ] `vm.json` and its policy reference; all parameters from the file.
- [ ] Wiring test: documents quote the hosting numbers; 24 h × `inr_per_hour` is under alarm 1.

### T3 — Key Vault and the sweep (R6, R8)
Files: `modules/azure-guardrails/vault.tf` (new), `variables.tf`, `envs/azure/main.tf`,
`scripts/ops/tf.py`, `azure_sweep.py`, `test_azure_sweep.py`, `.env.example`.
- [ ] Vault: RBAC, name from `KEY_VAULT_NAME` in `.env` (sensitive variable), soft delete on.
- [ ] Failing sweep tests: a VM, disk, public IP or NIC fails the sweep; `--expect-staging` allows
      exactly one of each; a vault, VNet and NSG always pass.
- [ ] Implement; add the free types to `sweep.allowed_types`.

### T4 — The brake deletes the VM (R4)
Files: `brake/brake_runbook.py`, `brake.tf`, `tests/test_brake_runbook.py`.
- [ ] Failing tests with the fake HTTP: order VM → NIC → IP → disk; waits until the VM is gone; 404
      is success; one failure does not stop the others; dry run deletes nothing; the deployment
      delete still runs if the VM delete fails.
- [ ] Implement with the standard library, a bounded wait, and only names from `guardrails.json`
      written in by Terraform.
- [ ] Custom role gains read and delete on VMs, NICs, public IPs and disks, on the resource group.

### T5 — Images (R2)
Files: `Dockerfile` (new), `.dockerignore`, `.github/workflows/images.yml` (new).
- [ ] Check GitHub's Arm runner label and its price for public repos on the day (Context7).
- [ ] One image for gateway and jobs: `uv sync --frozen` with the `screen` extra, `web/dist`, and the
      two screen models at the revisions in `models.json` (both Apache-2.0). Non-root.
- [ ] Workflow builds on the Arm runner, runs the screen's self-check inside the image, pushes to
      GHCR by digest. Actions pinned by commit, `packages: write` only on that job.

### T6 — The chart (R9, R10, R11)
Files: `deploy/chart/` (new), `scripts/dev/test_chart.py` (new, over `helm template`).
- [ ] Failing tests: images by digest; no `hostNetwork`; `automountServiceAccountToken: false`; each
      pod lists only its own secrets; **egress to `169.254.169.254` denied for every pod** (the VM's
      identity endpoint would hand any pod the vault); `LLM_HOSTED_ROUTES` empty and no Foundry key;
      the agent gets no `_WRITE_` or `SEED` value.
- [ ] Postgres, Ollama (model pulled once by a job), a seed job (migrate, `db_roles.py`, load
      `evals/company`), the gateway with an exec probe (it listens on `127.0.0.1` only).

### T7 — The staging root and the vault's contents (R3, R5, R7, R8)
Files: `infra/envs/azure-staging/`, `modules/staging-vm/` (`cloud-init.yaml`, tests),
`scripts/ops/staging.py` and test, `scripts/ops/vault_push.py` and test, `Makefile`.
- [ ] NSG: one inbound rule, TCP 22, source from `STAGING_SSH_FROM`; key login only.
- [ ] `cloud-init`: pinned k3s with its checksum; read secrets with the VM's identity into one
      Kubernetes Secret per pod; install the chart; a systemd timer deallocates after `max_hours`.
- [ ] VM identity: get secrets on the vault, deallocate on itself. Nothing else.
- [ ] `staging-up` refuses unless the guardrails check passes and both budgets are under their brake
      lines (as `foundry-up` does). `staging-down` destroys only the staging root.
- [ ] `vault_push.py` copies only a fixed list of names (database passwords, Jira read token and its
      two settings, Entra values, web allow-list). A test fails on any write or seed name. It never
      prints a value.
- [ ] **Go:** `guardrails-apply`, then `vault_push.py`.

### T8 — Live proof and close (R3 to R7, R11, R12)
- [ ] Brake dry run first. **Go**, `make staging-up`; time it.
- [ ] Refused: a second VM of another size. Port scan: only 22.
- [ ] Tunnel, sign in, ask; record time per answer and memory used.
- [ ] `make azure-sweep ARGS=--expect-staging`; Roshan runs `make staging-down`; `make azure-sweep`
      clean. Boot again (R3).
- [ ] Leave one VM up overnight on purpose (about ₹81 plus disk); next morning it is gone.
- [ ] Lab 11, journal, cost page, architecture overview and toml, README, ROADMAP, spec "Measured",
      dashboard, vault, Jira.

T1 also saw: aliases `virtualMachines/sku.name`, `storageProfile.osDisk.diskSizeGB` and
`storageProfile.dataDisks[*]`; all three providers registered.

**Progress, 2026-12-18:** T1 to T7 are written and committed; their code steps are done. Not yet
proven: the image build (first runs in CI), the cloud-init boot, the NetworkPolicy and the policy
rule against real Azure. T7's two gated steps and all of T8 remain.

**Progress, 2026-12-19:** the gated steps are done and the VM booted, answered and was deleted
(figures in Lab 11). T8 still open: brake dry run, refused size, port scan, `--expect-staging`
sweep, second boot, overnight VM, self-shutdown.

## Coverage

R1 T1, T2 · R2 T5 · R3 T7, T8 · R4 T4, T8 · R5 T7, T8 · R6 T3, T8 · R7 T7, T8 · R8 T3, T7 ·
R9 T6 · R10 T6 · R11 T6, T8 · R12 T8
