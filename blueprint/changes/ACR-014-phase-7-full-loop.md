# ACR-014: the whole loop on the VM, six targets, write tokens for a live session (SPEC-013)

| Field | Value |
|---|---|
| Kind | minor, but it **lets write tokens reach a cloud VM**, so it is high risk and reviewed as such |
| Version | ARCH-2.10 → ARCH-2.11 |
| Affects | K3, K9, K11, `blueprint/BASELINE.lock` |
| Impact | Four more pods on the VM; six make targets; one setting; the sweep gains a vault check. No table, role or grant changes, no new Azure resource |
| Status | approved (Roshan approved SPEC-013 on 2026-12-19) |

## Why

Slice 2 of Phase 7. See [ADR-0026](../../docs/adr/0026-phase-7-write-tokens-on-the-session-vm.md).

## Change

1. **K9:** `staging-run`, `staging-degrade`, `staging-recover`, `staging-records`, `staging-live`,
   `staging-dry`, making 59.
2. **K3:** `STAGING_RECORDS_DIR`.
3. **K11:** the sweep fails while a write setting is in the vault.

## What does not change

- Rule 3: `agent` and the gateway hold no write credential; only the executor writes.
- Cost guardrails, the one-VM rule, the brake.

## Alternatives considered

In ADR-0026.

## Rollback

`make staging-dry`, then `make staging-down`, and revert the chart.
