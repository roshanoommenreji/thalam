# ACR-013: one staging VM, a Key Vault, three targets (SPEC-012)

| Field | Value |
|---|---|
| Kind | minor, but it **relaxes one cost guardrail** (K11), so it is high risk and reviewed as such |
| Version | ARCH-2.9 → ARCH-2.10 |
| Affects | K3, K9, K11, `blueprint/BASELINE.lock` |
| Impact | One VM may exist; the brake deletes it; a Key Vault; three make targets; four settings. No table, role or grant changes |
| Status | approved (Roshan approved SPEC-012, ADR-0025 and the plan on 2026-12-18) |

## Why

Phase 7 starts on Azure. See [ADR-0025](../../docs/adr/0025-phase-7-one-vm-and-its-brake.md).

## Change

1. **K11:** virtual machines leave `not_allowed_types`; a custom rule allows one name and size with a
   bounded disk. The brake also deletes the VM, NIC, public IP and disk. The sweep fails on them
   unless `--expect-staging`. A Key Vault and a deallocate role join the guardrail module.
2. **K9:** `vault-push`, `staging-up`, `staging-down`, making 53.
3. **K3:** `KEY_VAULT_NAME`, `STAGING_SSH_FROM`, `STAGING_IMAGE_DIGEST`, `STAGING_SSH_KEY`.

## What does not change

- The model's guardrails, budgets, alerts and the ₹1,500 ceiling.
- Rule 3: the VM holds no write credential.

## Alternatives considered

In ADR-0025.

## Rollback

`make staging-down`, then revert the module and `make guardrails-apply`.
