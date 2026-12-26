# K11: Azure guardrails (the cost fence around the Claude deployment)

> **Live: frozen from day one.** Approved at G-truth (PR #26). Provider: C06 `azure-guardrails`
> (`infra/`, `scripts/ops/` Azure scripts, `guardrails.json`). **Risk: high** (money, cloud, and
> a runbook that deletes a resource). Confidence: high for the code and Terraform as written;
> UNCONFIRMED what is deployed right now: Azure was not queried, and the sources that say it is
> applied are Lab 00 and the 2026-11-22 journal. No resource name, region or ID is repeated here:
> they live in `infra/modules/azure-guardrails/guardrails.json`.

## `guardrails.json`: the one place the numbers live

Keys: `currency` (INR), `ceiling` 1500, `plan` 750, `region`, `search_region` (where the one free search service goes; ADR-0019), `resource_group`, `tags`,
`budgets` (`thalam-total`: 1500, alerts 70 / 85 / 95, brake at 95; `thalam-model`: 1000, alerts
50 / 80 / 100, brake at 100), `model` (Claude Haiku 5.5, format Anthropic, SKU GlobalStandard,
capacity 1, `capacity_cap` 3), `runaway` (tokens per minute per unit 1000, prices, `lag_days` 3),
`brake` (automation account, runbook, action group, a nightly schedule at 02:00 Asia/Kolkata,
`webhook_valid_days` 365), `policy` (assignment, allowed locations (the model's region, the search region and `global`), allowed account kinds (Foundry, and Content Safety on the free tier only: ADR-0035), allowed
search SKUs, `not_allowed_types`), `sweep` (`allowed_types`, and more). `scripts/dev/test_budget_wiring.py`
(SPEC-001-R18) fails unless ADR-0013, ADR-0014, CLAUDE.md, ROADMAP and the specs quote the same
numbers, and no code repeats them.

## Terraform

- Module `infra/modules/azure-guardrails` inputs: `foundry_name` (sensitive), `alert_email`
  (sensitive). Outputs: `resource_group`, `action_group`, `brake_runbook`.
- Environment `infra/envs/azure`: azurerm provider `~> 5.14`, Terraform `>= 1.11`, state local and gitignored.
- Resources: resource group, Foundry (Cognitive) account and project, a policy set and its
  assignment, two budgets, an Automation account with a Python runbook, webhook, nightly schedule,
  a custom role and its assignment, and a monitor action group.
- The deployment itself is **not** in Terraform: `make foundry-up` and `foundry-down` own it.

## Phase 7 additions (ACR-013, ADR-0025)

- `guardrails.json` gains `hosting` (VM name, size, OS disk, `max_hours`, price an hour) and
  `sweep.staging_types`. `not_allowed_types` no longer holds virtual machines; `policy/vm.json`
  allows exactly one. The policy still denies scale sets, AKS and the rest.
- The module takes `key_vault_name` (sensitive) and holds the Key Vault and the
  `Thalam self deallocate` role. A second root, `infra/envs/azure-staging`, holds the session's VM.
- The brake also deletes the VM, NIC, public IP and disk, in that order, with its own role for
  those four types. The sweep fails on any of them unless `--expect-staging`.
- The five write settings (`infra/modules/staging-vm/write-secrets.json`) are in the vault only
  during a live session (ADR-0026). The sweep fails while one is still there, or when the vault
  cannot be listed, with or without `--expect-staging`.

## Behaviour that must not change

1. **Parked by default.** `foundry_park.py up` creates the deployment only when every guardrail
   holds: the policy is assigned, both budgets exist with the agreed amounts, the brake is wired, and
   neither budget has reached its brake line this month; it then PUTs the deployment (model, SKU and capacity from the JSON). `down` deletes
   every deployment on the account and is always allowed. Exit 0 or 1; no name, address or ID is printed.
2. **The brake** (`brake_runbook.py`, stdlib): at a budget's brake line, and nightly at 02:00 IST,
   delete every deployment on the account. Tested offline (`test_brake_runbook.py`).
3. **Policy** holds the resource group to the one model, one deployment type and the capacity cap,
   and denies the types in `not_allowed_types` (VMs, AKS, NAT, gateways, Front Door, managed databases).
4. **`azure_sweep.py`** is read-only and exits 1 when a deployment exists while parked, a resource has a
   type off the allowed list, a Foundry IQ (search) service is on any tier but the free one (SPEC-006-R6), a
   tagged resource sits outside the group, or the policy, a budget or the brake is missing. `--expect-up` flips the parked check.
5. `.claude/settings.json` denies Claude Code from deleting the policy assignment, creating a policy
   exemption, deleting a budget or the action group, running `terraform destroy`, and listing Foundry
   keys (SPEC-001-R19).
6. Never weaken a guardrail to get unblocked; changing one needs an ADR first (CLAUDE.md rule 1).

## Change rule

Any edit to `guardrails.json`, the policy JSON, the role definition or the runbook is an ACR plus
the ADR that CLAUDE.md already demands. Its Terraform is not validated in CI (see the drift report).
